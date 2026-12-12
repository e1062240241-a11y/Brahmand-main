#!/usr/bin/env python3
"""
Populate complete Hindi translations for classic books into both
backend/data/classic_books/<book_id>.json and backend/data/classic_books_translations.db
using Groq multi-model rotation with per-model cooldown tracking and per-batch saving.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / ".env")

from services.classic_books_translator import (  # noqa: E402
    BOOK_DISPLAY_NAMES,
    _clean_english_for_mt,
    _hash_text,
    _init_db_sync,
    _is_valid_hindi,
    _parse_json_payload,
    _save_translations_sync,
    _split_text_for_mt,
)

DEFAULT_BOOK_IDS = (
    "devi-mahatmyam",
    "science-of-breath",
    "advaita-bodha-deepika",
    "devi-bhagavatam",
)
MODELS = ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b")
MAX_BATCH_ITEMS = 6
MAX_BATCH_CHARS = 1800
MAX_SINGLE_SECTION_CHARS = 1800

_cooldown_until: Dict[str, float] = {m: 0.0 for m in MODELS}
_model_cursor = 0


def _build_compact_prompt(book_id: str, chapter_number: int, chunk: List[Tuple[int, str]]) -> str:
    book_name = BOOK_DISPLAY_NAMES.get(book_id, book_id)
    payload = [{"id": pos, "english": text} for pos, (_, text) in enumerate(chunk)]
    return (
        f"Translate each passage from {book_name} (Ch {chapter_number}) into clear, respectful Hindi Devanagari. "
        "Keep proper nouns accurate in Devanagari; no English letters or markdown. "
        'Return ONLY JSON {"translations":[{"id":0,"hindi":"..."}]}.\n'
        f"Input:{json.dumps(payload, ensure_ascii=False)}"
    )


async def _groq_translate_chunk(
    client: httpx.AsyncClient,
    book_id: str,
    ch_num: int,
    chunk: List[Tuple[int, str]],
) -> Dict[int, str]:
    global _model_cursor
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not set")
    prompt = _build_compact_prompt(book_id, ch_num, chunk)

    for _round in range(6):
        now = time.monotonic()
        ordered = [MODELS[(_model_cursor + offset) % len(MODELS)] for offset in range(len(MODELS))]
        ready = [m for m in ordered if _cooldown_until[m] <= now]
        if not ready:
            soonest_model = min(ordered, key=lambda m: _cooldown_until[m])
            wait_sec = max(0.5, min(25.0, _cooldown_until[soonest_model] - now))
            await asyncio.sleep(wait_sec)
            ready = [soonest_model]

        for model in ready:
            _model_cursor = (MODELS.index(model) + 1) % len(MODELS)
            payload: Dict[str, Any] = {
                "model": model,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.15,
            }
            if model.startswith("openai/gpt-oss"):
                payload["reasoning_effort"] = "low"
            try:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                if resp.status_code == 200:
                    content = resp.json()["choices"][0]["message"]["content"]
                    parsed = _parse_json_payload(content, chunk)
                    out = {
                        idx: (val.get("hindi") or "").strip()
                        for idx, val in parsed.items()
                        if _is_valid_hindi((val.get("hindi") or "").strip())
                    }
                    if out:
                        return out
                elif resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after", "15") or 15)
                    _cooldown_until[model] = time.monotonic() + min(30.0, max(2.0, retry_after))
                else:
                    _cooldown_until[model] = time.monotonic() + 4.0
            except Exception:
                _cooldown_until[model] = time.monotonic() + 3.0
    return {}


async def _translate_long_section(
    client: httpx.AsyncClient,
    book_id: str,
    ch_num: int,
    text: str,
) -> str:
    cleaned = _clean_english_for_mt(text)
    parts = _split_text_for_mt(cleaned, max_chars=MAX_SINGLE_SECTION_CHARS)
    out_parts: List[str] = []
    for p_idx, part in enumerate(parts):
        res = await _groq_translate_chunk(client, book_id, ch_num, [(p_idx, part)])
        hi = res.get(p_idx, "")
        if not hi:
            return ""
        out_parts.append(hi)
    joined = "\n\n".join(out_parts).strip()
    return joined if _is_valid_hindi(joined) else ""


async def populate_book(book_id: str) -> bool:
    json_path = BACKEND_DIR / "data" / "classic_books" / f"{book_id}.json"
    if not json_path.exists():
        print(f"[{book_id}] Missing JSON: {json_path}", flush=True)
        return False

    data: Dict[str, Any] = json.loads(json_path.read_text(encoding="utf-8"))
    chapters: List[Dict[str, Any]] = data.get("chapters", [])

    async with httpx.AsyncClient(
        timeout=60.0,
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=4),
    ) as client:
        for ch in chapters:
            ch_num = int(ch["chapter"])
            sections = ch.get("sections", [])
            missing: List[Tuple[int, str]] = []
            for idx, sec in enumerate(sections):
                if not isinstance(sec, dict):
                    continue
                if _is_valid_hindi(sec.get("hindi", "")):
                    continue
                eng = (sec.get("text") or "").strip()
                if eng:
                    missing.append((idx, eng))

            if not missing:
                continue

            raw_by_idx = dict(missing)
            saved_in_ch = 0
            long_entries: List[Tuple[int, str, str, str]] = []

            short_items: List[Tuple[int, str]] = []
            for idx, eng in missing:
                if len(eng) > MAX_SINGLE_SECTION_CHARS:
                    hi = await _translate_long_section(client, book_id, ch_num, eng)
                    if hi:
                        sections[idx]["hindi"] = hi
                        long_entries.append((idx, _hash_text(eng), hi, ""))
                        saved_in_ch += 1
                else:
                    short_items.append((idx, _clean_english_for_mt(eng)))

            if long_entries:
                try:
                    _save_translations_sync(book_id, ch_num, long_entries)
                except Exception as db_exc:
                    print(f"[{book_id}] Ch {ch_num} DB sync skipped: {db_exc}", flush=True)
                json_path.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )

            batches: List[List[Tuple[int, str]]] = []
            cur_batch: List[Tuple[int, str]] = []
            cur_chars = 0
            for idx, clean_eng in short_items:
                if cur_batch and (
                    len(cur_batch) >= MAX_BATCH_ITEMS or cur_chars + len(clean_eng) > MAX_BATCH_CHARS
                ):
                    batches.append(cur_batch)
                    cur_batch = []
                    cur_chars = 0
                cur_batch.append((idx, clean_eng))
                cur_chars += len(clean_eng)
            if cur_batch:
                batches.append(cur_batch)

            for batch in batches:
                res = await _groq_translate_chunk(client, book_id, ch_num, batch)
                still_missing = [(idx, txt) for idx, txt in batch if idx not in res]
                for idx, txt in still_missing:
                    single = await _groq_translate_chunk(client, book_id, ch_num, [(idx, txt)])
                    res.update(single)

                db_entries: List[Tuple[int, str, str, str]] = []
                for idx, _ in batch:
                    hi = res.get(idx, "")
                    if hi:
                        sections[idx]["hindi"] = hi
                        db_entries.append((idx, _hash_text(raw_by_idx[idx]), hi, ""))
                if db_entries:
                    try:
                        _save_translations_sync(book_id, ch_num, db_entries)
                    except Exception as db_exc:
                        print(f"[{book_id}] Ch {ch_num} DB sync skipped: {db_exc}", flush=True)
                    json_path.write_text(
                        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    saved_in_ch += len(db_entries)
            print(f"[{book_id}] Ch {ch_num}: saved {saved_in_ch}/{len(missing)}", flush=True)

    total = sum(len(ch.get("sections", [])) for ch in chapters)
    with_hindi = sum(
        1
        for ch in chapters
        for sec in ch.get("sections", [])
        if _is_valid_hindi(sec.get("hindi", ""))
    )
    print(f"[{book_id}] Completed: {with_hindi}/{total} Hindi sections.", flush=True)
    return with_hindi == total


async def main() -> int:
    _init_db_sync()
    book_ids = sys.argv[1:] or list(DEFAULT_BOOK_IDS)
    all_ok = True
    for book_id in book_ids:
        ok = await populate_book(book_id)
        if not ok:
            all_ok = False
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
