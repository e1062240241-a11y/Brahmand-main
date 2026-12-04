import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

TRANSLATIONS_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "upanishads_translations.db"
BATCH_SIZE = 15

UPANISHAD_ENGLISH_NAMES = {
    1: "Isha Upanishad",
    2: "Kena Upanishad",
    3: "Katha Upanishad",
    4: "Prashna Upanishad",
    5: "Mundaka Upanishad",
    6: "Mandukya Upanishad",
    7: "Taittiriya Upanishad",
    8: "Aitareya Upanishad",
    9: "Chandogya Upanishad",
    10: "Brihadaranyaka Upanishad",
    11: "Shvetashvatara Upanishad",
    12: "Kaushitaki Upanishad",
    13: "Maitrayani Upanishad",
    14: "Kaivalya Upanishad",
    15: "Jabala Upanishad",
    16: "Mahanarayana Upanishad",
    17: "Vajrasuchika Upanishad",
    18: "Akshamalika Upanishad",
    19: "Dhyanabindu Upanishad",
    20: "Amritanada Upanishad",
}

_db_init_lock = asyncio.Lock()
_db_initialized = False
_in_flight: Dict[Tuple[int, int], asyncio.Future] = {}


def _hash_sanskrit(text: str) -> str:
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


def _init_db_sync() -> None:
    TRANSLATIONS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS translations (
                book_number INTEGER NOT NULL,
                verse_index INTEGER NOT NULL,
                text_hash TEXT NOT NULL,
                hindi TEXT NOT NULL,
                english TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY (book_number, verse_index)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_upanishads_text_hash ON translations(text_hash)"
        )
        conn.commit()


async def _ensure_db() -> None:
    global _db_initialized
    if _db_initialized:
        return
    async with _db_init_lock:
        if not _db_initialized:
            await asyncio.to_thread(_init_db_sync)
            _db_initialized = True


def _get_chapter_map_sync(chapter_number: int) -> Dict[int, Dict[str, str]]:
    if not TRANSLATIONS_DB_PATH.exists():
        return {}
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        rows = conn.execute(
            "SELECT verse_index, hindi, english FROM translations WHERE book_number = ?",
            (chapter_number,),
        ).fetchall()
    return {
        int(idx): {"hindi": hindi, "english": english}
        for idx, hindi, english in rows
        if hindi or english
    }


async def get_upanishad_translations_map(chapter_number: int) -> Dict[int, Dict[str, str]]:
    """Return cached Hindi & English translations keyed by 0-based mantra index for an Upanishad."""
    await _ensure_db()
    return await asyncio.to_thread(_get_chapter_map_sync, chapter_number)


def _lookup_cached_items_sync(
    chapter_number: int,
    items: List[Tuple[int, str]],
) -> Dict[int, Dict[str, str]]:
    if not items or not TRANSLATIONS_DB_PATH.exists():
        return {}

    result: Dict[int, Dict[str, str]] = {}
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        indices = [idx for idx, _ in items]
        placeholders = ",".join("?" for _ in indices)
        rows = conn.execute(
            f"""
            SELECT verse_index, text_hash, hindi, english
            FROM translations
            WHERE book_number = ? AND verse_index IN ({placeholders})
            """,
            [chapter_number, *indices],
        ).fetchall()

        by_index: Dict[int, Tuple[str, str, str]] = {
            int(r[0]): (r[1], r[2], r[3]) for r in rows
        }
        missing_hashes: List[Tuple[int, str]] = []
        for idx, text in items:
            t_hash = _hash_sanskrit(text) if text else ""
            cached = by_index.get(idx)
            if cached and (not t_hash or cached[0] == t_hash):
                if cached[1] or cached[2]:
                    result[idx] = {"hindi": cached[1], "english": cached[2]}
                    continue
            if t_hash:
                missing_hashes.append((idx, t_hash))

        if missing_hashes:
            hashes = list({h for _, h in missing_hashes})
            h_placeholders = ",".join("?" for _ in hashes)
            hash_rows = conn.execute(
                f"""
                SELECT text_hash, hindi, english
                FROM translations
                WHERE text_hash IN ({h_placeholders})
                """,
                hashes,
            ).fetchall()
            by_hash = {r[0]: (r[1], r[2]) for r in hash_rows if r[1] or r[2]}
            for idx, t_hash in missing_hashes:
                if t_hash in by_hash:
                    hi, en = by_hash[t_hash]
                    result[idx] = {"hindi": hi, "english": en}

    return result


def _save_translations_sync(
    chapter_number: int,
    entries: List[Tuple[int, str, str, str]],
) -> None:
    if not entries:
        return
    now = int(time.time())
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        conn.executemany(
            """
            INSERT INTO translations (book_number, verse_index, text_hash, hindi, english, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(book_number, verse_index) DO UPDATE SET
                text_hash = excluded.text_hash,
                hindi = excluded.hindi,
                english = excluded.english,
                updated_at = excluded.updated_at
            """,
            [(chapter_number, idx, t_hash, hi, en, now) for idx, t_hash, hi, en in entries],
        )
        conn.commit()


def _parse_json_payload(raw: str, chunk: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    cleaned = (raw or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    data = json.loads(cleaned)
    rows = data.get("translations") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return {}

    chunk_indices = [idx for idx, _ in chunk]
    chunk_index_set = set(chunk_indices)
    parsed: Dict[int, Dict[str, str]] = {}

    for pos, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        hindi = str(row.get("hindi") or "").strip()
        english = str(row.get("english") or "").strip()
        if not (hindi or english):
            continue

        raw_id = row.get("id")
        if raw_id is None:
            raw_id = row.get("index")

        target_idx: Optional[int] = None
        if raw_id is not None:
            try:
                num_id = int(raw_id)
                if 0 <= num_id < len(chunk_indices) and (row.get("id") is not None or num_id not in chunk_index_set):
                    target_idx = chunk_indices[num_id]
                elif num_id in chunk_index_set:
                    target_idx = num_id
            except (TypeError, ValueError):
                target_idx = None

        if target_idx is None and pos < len(chunk_indices):
            target_idx = chunk_indices[pos]

        if target_idx is not None:
            parsed[target_idx] = {"hindi": hindi, "english": english}

    return parsed


def _build_translation_prompt(chapter_number: int, chunk: List[Tuple[int, str]]) -> str:
    upanishad_name = UPANISHAD_ENGLISH_NAMES.get(chapter_number, f"Upanishad {chapter_number}")
    payload = [{"id": pos, "text": text} for pos, (_, text) in enumerate(chunk)]
    return (
        f"You are a Sanskrit and Vedanta scholar translating mantras from the {upanishad_name}.\n"
        "For each Sanskrit mantra below, provide:\n"
        "1. `hindi`: A complete, faithful, clear Hindi translation in pure modern Devanagari.\n"
        "2. `english`: A complete, faithful, clear English translation.\n"
        "Rules:\n"
        "- Translate ALL lines of the mantra completely; never skip or summarize lines.\n"
        "- Preserve Vedantic terms and sage names accurately (e.g., Brahman, Atman, Omkara, Prana, Nachiketa, Pippalada, Yajnavalkya).\n"
        "- NEVER include asterisks `*`, footnote markers, markdown, Devanagari inside `english`, or Latin/English letters inside `hindi`.\n"
        "- Return one entry for EVERY `id` in the input, preserving the exact `id`.\n"
        "- Return ONLY valid JSON in the exact schema:\n"
        '{"translations":[{"id":0,"hindi":"...","english":"..."}]}\n\n'
        f"Input:\n{json.dumps(payload, ensure_ascii=False)}"
    )


async def _call_openrouter(prompt: str, chunk: List[Tuple[int, str]], model: str) -> Dict[int, Dict[str, str]]:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.15,
            },
        )
    if resp.status_code != 200:
        raise RuntimeError(f"OpenRouter {model} HTTP {resp.status_code}: {resp.text[:200]}")

    body = resp.json()
    content = body["choices"][0]["message"]["content"]
    return _parse_json_payload(content, chunk)


async def _call_gemini(prompt: str, chunk: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    def _run() -> Dict[int, Dict[str, str]]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.15,
            ),
        )
        return _parse_json_payload(resp.text or "", chunk)

    return await asyncio.to_thread(_run)


async def _translate_chunk(chapter_number: int, chunk: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    prompt = _build_translation_prompt(chapter_number, chunk)
    errors: List[str] = []

    for model in ("openai/gpt-4o-mini", "meta-llama/llama-3.3-70b-instruct"):
        try:
            result = await _call_openrouter(prompt, chunk, model)
            if result:
                return result
        except Exception as exc:
            errors.append(f"{model}: {exc}")

    try:
        result = await _call_gemini(prompt, chunk)
        if result:
            return result
    except Exception as exc:
        errors.append(f"gemini-2.5-flash: {exc}")

    raise RuntimeError("All Upanishads translation providers failed: " + " | ".join(errors))


async def translate_upanishads_batch(
    chapter_number: int,
    items: List[Tuple[int, str]],
) -> Dict[int, Dict[str, str]]:
    """Return Hindi & English translations for the requested Upanishad mantras, translating and caching misses."""
    await _ensure_db()

    deduped: List[Tuple[int, str]] = []
    seen: set[int] = set()
    for idx, text in items:
        if idx in seen or not (text or "").strip():
            continue
        seen.add(idx)
        deduped.append((idx, text.strip()))

    if not deduped:
        return {}

    results = await asyncio.to_thread(_lookup_cached_items_sync, chapter_number, deduped)

    missing = [(idx, text) for idx, text in deduped if idx not in results]
    if not missing:
        return results

    wait_futures: Dict[int, asyncio.Future] = {}
    to_translate: List[Tuple[int, str]] = []
    loop = asyncio.get_running_loop()

    for idx, text in missing:
        key = (chapter_number, idx)
        if key in _in_flight:
            wait_futures[idx] = _in_flight[key]
        else:
            fut = loop.create_future()
            _in_flight[key] = fut
            wait_futures[idx] = fut
            to_translate.append((idx, text))

    if to_translate:
        try:
            for start in range(0, len(to_translate), BATCH_SIZE):
                chunk = to_translate[start : start + BATCH_SIZE]
                translated = await _translate_chunk(chapter_number, chunk)
                entries_to_save: List[Tuple[int, str, str, str]] = []

                for idx, text in chunk:
                    key = (chapter_number, idx)
                    entry = translated.get(idx)
                    if entry and (entry.get("hindi") or entry.get("english")):
                        entries_to_save.append(
                            (idx, _hash_sanskrit(text), entry["hindi"], entry["english"])
                        )
                        results[idx] = entry
                        fut = _in_flight.pop(key, None)
                        if fut and not fut.done():
                            fut.set_result(entry)
                    else:
                        fut = _in_flight.pop(key, None)
                        if fut and not fut.done():
                            fut.set_result(None)

                if entries_to_save:
                    await asyncio.to_thread(_save_translations_sync, chapter_number, entries_to_save)
        except Exception as exc:
            logger.warning("Upanishads batch translation error for chapter %s: %s", chapter_number, exc)
            for idx, _ in to_translate:
                fut = _in_flight.pop((chapter_number, idx), None)
                if fut and not fut.done():
                    fut.set_exception(exc)

    for idx, fut in wait_futures.items():
        if idx in results:
            continue
        try:
            val = await fut
            if val:
                results[idx] = val
        except Exception:
            pass

    return results
