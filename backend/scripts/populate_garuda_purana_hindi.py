#!/usr/bin/env python3
"""
Populate complete Hindi translations for all 16 chapters (654 sections) of
Garuda Purana into both backend/data/classic_books/garuda-purana.json and
backend/data/classic_books_translations.db.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.classic_books_translator import (  # noqa: E402
    _hash_text,
    _init_db_sync,
    _is_valid_hindi,
    _save_translations_sync,
    _translate_single_google,
)

BOOK_ID = "garuda-purana"
JSON_PATH = BACKEND_DIR / "data" / "classic_books" / f"{BOOK_ID}.json"
CONCURRENCY = 8
MAX_RETRIES = 3


async def _translate_with_retry(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    ch_num: int,
    idx: int,
    text: str,
) -> Tuple[int, int, str, str]:
    async with sem:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                hi = await _translate_single_google(client, text)
                if _is_valid_hindi(hi):
                    return (ch_num, idx, text, hi)
            except Exception:
                pass
            if attempt < MAX_RETRIES:
                await asyncio.sleep(0.5 * attempt)
    return (ch_num, idx, text, "")


async def main() -> int:
    _init_db_sync()
    data: Dict[str, Any] = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    chapters: List[Dict[str, Any]] = data.get("chapters", [])

    tasks = []
    sem = asyncio.Semaphore(CONCURRENCY)

    async with httpx.AsyncClient(timeout=25.0) as client:
        for ch in chapters:
            ch_num = int(ch["chapter"])
            sections = ch.get("sections", [])
            for idx, sec in enumerate(sections):
                if not isinstance(sec, dict):
                    continue
                if _is_valid_hindi(sec.get("hindi", "")):
                    continue
                eng = (sec.get("text") or "").strip()
                if eng:
                    tasks.append(_translate_with_retry(client, sem, ch_num, idx, eng))

        print(f"Translating {len(tasks)} Garuda Purana sections...", flush=True)
        results = await asyncio.gather(*tasks)

    by_chapter: Dict[int, List[Tuple[int, str, str, str]]] = {}
    failed = 0
    for ch_num, idx, eng, hi in results:
        if not hi:
            failed += 1
            continue
        by_chapter.setdefault(ch_num, []).append((idx, _hash_text(eng), hi, ""))

    ch_map = {int(ch["chapter"]): ch for ch in chapters}
    for ch_num, entries in by_chapter.items():
        ch = ch_map[ch_num]
        sections = ch["sections"]
        for idx, _, hi, _ in entries:
            sections[idx]["hindi"] = hi
        _save_translations_sync(BOOK_ID, ch_num, entries)

    JSON_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    total = sum(len(ch.get("sections", [])) for ch in chapters)
    with_hindi = sum(
        1
        for ch in chapters
        for sec in ch.get("sections", [])
        if _is_valid_hindi(sec.get("hindi", ""))
    )
    print(f"Done. Valid Hindi sections: {with_hindi}/{total} (failed this run: {failed})")
    return 0 if with_hindi == total else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
