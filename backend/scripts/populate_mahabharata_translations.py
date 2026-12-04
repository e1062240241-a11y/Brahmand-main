#!/usr/bin/env python3
"""
Populate complete Hindi and English translations for all 18 Parvas (73,821 shlokas)
of the Mahabharata into both SQLite (backend/data/mahabharata_translations.db) and
the per-book JSON files (mahabharata_book_1..18.json).

English translations are aligned from the Apache-2.0 JDhruv14/Mahabharata BORI
Critical Edition dataset, missing ~369 verses are translated from Sanskrit, and
Hindi translations are generated in parallel batches with automatic bisection and
resumable SQLite checkpointing.
"""

import asyncio
import csv
import hashlib
import json
import re
import sqlite3
import sys
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = (
    BACKEND_DIR
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Mahabharata"
)
DB_PATH = BACKEND_DIR / "data" / "mahabharata_translations.db"
DEFAULT_CSV_PATH = (
    Path("/Users/Developer/.gemini/antigravity-cli/brain")
    / "7fa1c0d4-e590-4ffb-8cd9-5b8fc39feec8"
    / "scratch"
    / "mahabharata_data.csv"
)

BATCH_SIZE = 35
CONCURRENCY = 4
WAVE_BATCHES = 20
DELIMITER = "\n\n◊◊◊\n\n"
_cooldown_lock = asyncio.Lock()
_cooldown_until = 0.0

IAST_DIGRAPHS = [
    ("ñc", "nch"), ("Ñc", "Nch"),
    ("ñj", "nj"), ("Ñj", "Nj"),
    ("ñch", "nch"), ("Ñch", "Nch"),
]

IAST_MAP = {
    "ā": "a", "Ā": "A", "ī": "i", "Ī": "I", "ū": "u", "Ū": "U",
    "ṛ": "ri", "Ṛ": "Ri", "ṝ": "ri", "Ṝ": "Ri", "ḷ": "lri", "Ḷ": "Lri",
    "ṅ": "ng", "Ṅ": "Ng", "ñ": "ny", "Ñ": "Ny",
    "ṭ": "t", "Ṭ": "T", "ḍ": "d", "Ḍ": "D", "ṇ": "n", "Ṇ": "N",
    "ś": "sh", "Ś": "Sh", "ṣ": "sh", "Ṣ": "Sh",
    "ḥ": "h", "Ḥ": "H", "ṁ": "m", "Ṁ": "M", "ṃ": "m", "Ṃ": "M",
}


def clean_iast_for_mt(text: str) -> str:
    s = (text or "").replace("Vaiśaṃpāyana", "Vaisampayana").replace("Vaishampayana", "Vaisampayana")
    for k, v in IAST_DIGRAPHS:
        s = s.replace(k, v)
    for k, v in IAST_MAP.items():
        s = s.replace(k, v)
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").strip()


def norm_sanskrit(s: str) -> str:
    s = re.sub(r"\[[^\]]+\]", "", s or "")
    s = s.replace("ॊ", "ो").replace("ॆ", "े").replace("रसयह", "ऋषयः")
    s = re.sub(r"[^\u0900-\u097F]", "", s)
    return re.sub(r"[\u0902\u0903\u094D]", "", s)


def hash_sanskrit(text: str) -> str:
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    try:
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
            "CREATE INDEX IF NOT EXISTS idx_mahabharata_text_hash ON translations(text_hash)"
        )
        conn.commit()
    finally:
        conn.close()


def load_existing_db(book_number: int) -> Dict[int, Tuple[str, str]]:
    if not DB_PATH.exists():
        return {}
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    try:
        rows = conn.execute(
            "SELECT verse_index, hindi, english FROM translations WHERE book_number = ?",
            (book_number,),
        ).fetchall()
    finally:
        conn.close()
    valid: Dict[int, Tuple[str, str]] = {}
    for idx, hi, en in rows:
        hi_s = (hi or "").strip()
        en_s = (en or "").strip()
        if hi_s and en_s and re.search(r"[\u0900-\u097F]", hi_s) and not re.search(r"[A-Za-z]{3,}", hi_s):
            valid[int(idx)] = (hi_s, en_s)
    return valid


def save_book_to_db(book_number: int, entries: List[Tuple[int, str, str, str]]) -> None:
    if not entries:
        return
    now = int(time.time())
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    try:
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
            [(book_number, idx, th, hi, en, now) for idx, th, hi, en in entries],
        )
        conn.commit()
    finally:
        conn.close()


def align_book_english(json_rows: List[Dict[str, Any]], csv_rows: List[Dict[str, str]]) -> List[str]:
    """Align CSV English translations to JSON rows chapter-by-chapter, verifying Sanskrit similarity."""
    j_by_ch: Dict[int, List[Tuple[int, Dict[str, Any]]]] = {}
    for idx, row in enumerate(json_rows):
        ch = int(row.get("chapter") or 0)
        j_by_ch.setdefault(ch, []).append((idx, row))

    c_by_ch: Dict[int, List[Dict[str, str]]] = {}
    for row in csv_rows:
        ch = int(row.get("chapter_no") or 0)
        c_by_ch.setdefault(ch, []).append(row)

    english_out = [""] * len(json_rows)

    for ch, j_items in j_by_ch.items():
        c_items = c_by_ch.get(ch, [])
        if not c_items:
            continue

        if len(j_items) == len(c_items):
            pos_ok = True
            for (_, jr), cr in zip(j_items, c_items):
                jt = norm_sanskrit(jr.get("text", ""))
                ct = norm_sanskrit(cr.get("sanskrit_text", ""))
                if jt[:25] not in ct and ct[:25] not in jt:
                    if SequenceMatcher(None, jt[-70:], ct[-70:]).ratio() < 0.45:
                        pos_ok = False
                        break
            if pos_ok:
                for (j_idx, _), c_row in zip(j_items, c_items):
                    english_out[j_idx] = (c_row.get("translation") or "").strip()
                continue

        c_norms = [norm_sanskrit(r.get("sanskrit_text", "")) for r in c_items]
        pairs = []
        for j_idx, j_row in j_items:
            jn = norm_sanskrit(j_row.get("text", ""))
            for ci, cn in enumerate(c_norms):
                if jn and cn and (jn[-35:] in cn or cn[-35:] in jn):
                    score = 0.99
                else:
                    score = SequenceMatcher(None, jn[-80:], cn[-80:]).ratio()
                if score >= 0.50:
                    pairs.append((score, j_idx, ci))
        pairs.sort(reverse=True)
        used_j, used_c = set(), set()
        for _, j_idx, ci in pairs:
            if j_idx not in used_j and ci not in used_c:
                used_j.add(j_idx)
                used_c.add(ci)
                english_out[j_idx] = (c_items[ci].get("translation") or "").strip()

    return english_out


async def gtx_translate(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    text: str,
    sl: str,
    tl: str,
) -> str:
    global _cooldown_until
    for attempt in range(8):
        try:
            now = time.monotonic()
            if now < _cooldown_until:
                await asyncio.sleep(_cooldown_until - now)

            async with sem:
                resp = await client.post(
                    "https://translate.googleapis.com/translate_a/single",
                    params={"client": "gtx", "sl": sl, "tl": tl, "dt": "t"},
                    data={"q": text},
                )
            if resp.status_code == 200:
                data = resp.json()
                return "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
            if resp.status_code in (302, 429, 500, 502, 503, 504):
                wait_sec = min(60.0, 5.0 * (attempt + 1))
                async with _cooldown_lock:
                    _cooldown_until = max(_cooldown_until, time.monotonic() + wait_sec)
                print(f"    [rate-limit HTTP {resp.status_code}] cooling down {wait_sec:.0f}s...", flush=True)
                await asyncio.sleep(wait_sec)
                continue
            raise RuntimeError(f"HTTP {resp.status_code}")
        except Exception:
            if attempt == 7:
                raise
            await asyncio.sleep(min(30.0, 2.0 * (attempt + 1)))
    return ""


async def translate_batch_recursive(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    items: List[Tuple[int, str]],
    sl: str,
    tl: str,
) -> Dict[int, str]:
    if not items:
        return {}
    if len(items) == 1:
        idx, text = items[0]
        translated = await gtx_translate(client, sem, text, sl, tl)
        return {idx: translated}

    joined = DELIMITER.join(text for _, text in items)
    translated_joined = await gtx_translate(client, sem, joined, sl, tl)
    parts = [p.strip() for p in translated_joined.split("◊◊◊")]

    if len(parts) == len(items) and all(parts):
        return {idx: part for (idx, _), part in zip(items, parts)}

    mid = len(items) // 2
    left = await translate_batch_recursive(client, sem, items[:mid], sl, tl)
    right = await translate_batch_recursive(client, sem, items[mid:], sl, tl)
    left.update(right)
    return left


async def process_book(
    book_number: int,
    json_path: Path,
    csv_rows: List[Dict[str, str]],
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    refresh_book_1_prefix: bool = False,
) -> None:
    t0 = time.time()
    with json_path.open("r", encoding="utf-8") as f:
        json_rows: List[Dict[str, Any]] = json.load(f)

    existing_db = load_existing_db(book_number)
    aligned_en = align_book_english(json_rows, csv_rows)

    # First pass: collect existing + aligned English
    final_en: List[str] = [""] * len(json_rows)
    final_hi: List[str] = [""] * len(json_rows)
    missing_en_items: List[Tuple[int, str]] = []

    for idx, row in enumerate(json_rows):
        force_refresh = refresh_book_1_prefix and book_number == 1 and idx < 60
        if not force_refresh and idx in existing_db:
            hi, en = existing_db[idx]
            final_hi[idx] = hi
            final_en[idx] = en
            continue

        csv_en = aligned_en[idx]
        if csv_en:
            final_en[idx] = csv_en
        else:
            existing_json_trans = row.get("translations") if isinstance(row.get("translations"), dict) else {}
            if not force_refresh and existing_json_trans.get("english") and existing_json_trans.get("hindi"):
                final_en[idx] = str(existing_json_trans["english"]).strip()
                final_hi[idx] = str(existing_json_trans["hindi"]).strip()
            else:
                clean_sa = (row.get("text") or "").replace("ॊ", "ो").replace("ॆ", "े").strip()
                if clean_sa:
                    missing_en_items.append((idx, clean_sa))

    # Translate any missing English (~369 verses across whole Mahabharata)
    if missing_en_items:
        print(f"  Book {book_number}: translating {len(missing_en_items)} missing Sanskrit->English...")
        for start in range(0, len(missing_en_items), 15):
            chunk = missing_en_items[start : start + 15]
            res_en = await translate_batch_recursive(client, sem, chunk, "sa", "en")
            for idx, en_val in res_en.items():
                final_en[idx] = en_val

    # Collect verses needing Hindi translation
    need_hi: List[Tuple[int, str]] = []
    for idx in range(len(json_rows)):
        if final_hi[idx]:
            continue
        en_text = final_en[idx]
        if en_text:
            mt_input = clean_iast_for_mt(en_text) or en_text
            need_hi.append((idx, mt_input))

    if need_hi:
        print(f"  Book {book_number}: translating {len(need_hi)} English->Hindi verses...")
        batches = [need_hi[i : i + BATCH_SIZE] for i in range(0, len(need_hi), BATCH_SIZE)]
        # Process in chunks of WAVE_BATCHES to checkpoint DB regularly
        for w_start in range(0, len(batches), WAVE_BATCHES):
            wave = batches[w_start : w_start + WAVE_BATCHES]
            results = await asyncio.gather(
                *(translate_batch_recursive(client, sem, b, "en", "hi") for b in wave)
            )
            db_entries: List[Tuple[int, str, str, str]] = []
            for res_map in results:
                for idx, hi_val in res_map.items():
                    final_hi[idx] = hi_val
                    db_entries.append(
                        (
                            idx,
                            hash_sanskrit(json_rows[idx].get("text", "")),
                            hi_val,
                            final_en[idx],
                        )
                    )
            save_book_to_db(book_number, db_entries)
    else:
        # Ensure all rows from JSON/CSV are synced to DB
        db_entries = [
            (idx, hash_sanskrit(json_rows[idx].get("text", "")), final_hi[idx], final_en[idx])
            for idx in range(len(json_rows))
            if final_hi[idx] and final_en[idx] and idx not in existing_db
        ]
        if db_entries:
            save_book_to_db(book_number, db_entries)

    # Update JSON file with translations
    for idx, row in enumerate(json_rows):
        row["translations"] = {
            "hindi": final_hi[idx],
            "english": final_en[idx],
        }

    tmp_path = json_path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(json_rows, f, ensure_ascii=False)
    tmp_path.replace(json_path)

    hi_count = sum(1 for x in final_hi if x)
    en_count = sum(1 for x in final_en if x)
    print(
        f"Book {book_number:2d} done in {time.time() - t0:.1f}s | "
        f"total={len(json_rows)} hi={hi_count} en={en_count}",
        flush=True,
    )


async def main() -> None:
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CSV_PATH
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV dataset not found: {csv_path}")

    init_db()

    with csv_path.open("r", encoding="utf-8-sig") as f:
        csv_all = list(csv.DictReader(f))

    by_book: Dict[int, List[Dict[str, str]]] = {}
    book_order: List[str] = []
    book_name_to_num: Dict[str, int] = {}
    for row in csv_all:
        bname = row["book_name"]
        if bname not in book_name_to_num:
            book_order.append(bname)
            book_name_to_num[bname] = len(book_order)
        bnum = book_name_to_num[bname]
        by_book.setdefault(bnum, []).append(row)

    sem = asyncio.Semaphore(CONCURRENCY)
    async with httpx.AsyncClient(timeout=25.0) as client:
        for book_num in range(1, 19):
            json_path = DATA_DIR / f"mahabharata_book_{book_num}.json"
            await process_book(
                book_num,
                json_path,
                by_book.get(book_num, []),
                client,
                sem,
                refresh_book_1_prefix=False,
            )


if __name__ == "__main__":
    asyncio.run(main())
