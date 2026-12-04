#!/usr/bin/env python3
"""
Populate complete Hindi and English translations for all 10 Mandalas (1,027 Suktas)
of the Rigveda Samhita into both SQLite (backend/data/rigveda_translations.db) and
the per-mandala JSON files (rigveda_mandala_1..10.json).

English translations are assembled per Sukta from the Apache-2.0 JDhruv14/RigVeda
dataset (H. H. Wilson edition) with OCR artifact normalization, and Hindi translations
are generated in parallel batches with automatic bisection and resumable SQLite
checkpointing.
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
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = (
    BACKEND_DIR
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Rigveda"
)
DB_PATH = BACKEND_DIR / "data" / "rigveda_translations.db"
CSV_PATH = Path(
    "/Users/Developer/.gemini/antigravity-cli/brain/b26f9ed5-ee77-41b7-9206-f377714af335/scratch/rigveda_data.csv"
)

MT_SITE_PACKAGES = "/Users/Developer/.gemini/antigravity-cli/brain/9a22b62f-7b81-4aff-8730-eb9f17958dbe/scratch/mt_venv/lib/python3.14/site-packages"
if MT_SITE_PACKAGES not in sys.path and Path(MT_SITE_PACKAGES).exists():
    sys.path.insert(0, MT_SITE_PACKAGES)

import translators as ts  # noqa: E402

BATCH_SIZE = 5
MAX_BATCH_CHARS = 1800
CONCURRENCY = 8
WAVE_BATCHES = 24
DELIMITER = "\n\n◊◊◊\n\n"

IAST_MAP = {
    "ā": "a", "Ā": "A", "ī": "i", "Ī": "I", "ū": "u", "Ū": "U",
    "ṛ": "ri", "Ṛ": "Ri", "ṝ": "ri", "Ṝ": "Ri", "ḷ": "lri", "Ḷ": "Lri",
    "ṅ": "ng", "Ṅ": "Ng", "ñ": "ny", "Ñ": "Ny",
    "ṭ": "t", "Ṭ": "T", "ḍ": "d", "Ḍ": "D", "ṇ": "n", "Ṇ": "N",
    "ś": "sh", "Ś": "Sh", "ṣ": "sh", "Ṣ": "Sh",
    "ḥ": "h", "Ḥ": "H", "ṁ": "m", "Ṁ": "M", "ṃ": "m", "Ṃ": "M",
    "ḻ": "l", "Ḻ": "L",
}

PLURAL_OCR_MAP = {
    "ce": "place",
    "ced": "placed",
    "ces": "places",
    "cing": "placing",
    "ceof": "place of",
    "cedthe": "placed the",
    "ase": "please",
    "ased": "pleased",
    "asd": "pleased",
    "ases": "pleases",
    "asing": "pleasing",
    "asingto": "pleasing to",
    "asure": "pleasure",
    "asures": "pleasures",
    "asurable": "pleasurable",
    "asant": "pleasant",
    "asantly": "pleasantly",
    "nt": "plant",
    "nts": "plants",
    "ns": "plants",
    "nted": "planted",
    "ntiful": "plentiful",
    "ntifully": "plentifully",
    "nty": "plenty",
    "nge": "plunge",
    "nges": "plunges",
    "nged": "plunged",
    "nging": "plunging",
    "ugh": "plough",
    "ughs": "ploughs",
    "ughman": "ploughman",
    "y": "play",
    "ying": "playing",
    "yfully": "playfully",
    "cid": "placid",
    "cidly": "placidly",
    "tes": "plates",
    "tters": "platters",
    "nets": "planets",
    "nks": "planks",
    "mp": "plump",
    "nder": "plunder",
    "nders": "plunders",
    "ndered": "plundered",
    "ndering": "plundering",
    "nderers": "plunderers",
    "in": "plain",
    "ins": "plains",
    "dge": "pledge",
    "nitude": "plenitude",
    "cable": "placable",
    "ck": "pluck",
    "nes": "planes",
    "gues": "plagues",
    "ed": "plead",
    "ing": "pleading",
    "ti": "Plati",
    "yoga": "Playoga",
    "_yoga": "Playoga",
}


def hash_sanskrit(text: str) -> str:
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(DB_PATH), timeout=30.0) as conn:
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
            "CREATE INDEX IF NOT EXISTS idx_rigveda_text_hash ON translations(text_hash)"
        )
        conn.commit()


def load_existing_db(mandala_number: int) -> Dict[int, Tuple[str, str]]:
    if not DB_PATH.exists():
        return {}
    with sqlite3.connect(str(DB_PATH), timeout=30.0) as conn:
        rows = conn.execute(
            "SELECT verse_index, hindi, english FROM translations WHERE book_number = ?",
            (mandala_number,),
        ).fetchall()
    return {
        int(idx): (hi.strip(), en.strip())
        for idx, hi, en in rows
        if hi and en and re.search(r"[\u0900-\u097F]", hi)
    }


def save_mandala_to_db(mandala_number: int, entries: List[Tuple[int, str, str, str]]) -> None:
    if not entries:
        return
    now = int(time.time())
    with sqlite3.connect(str(DB_PATH), timeout=30.0) as conn:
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
            [(mandala_number, idx, th, hi, en, now) for idx, th, hi, en in entries],
        )
        conn.commit()


def clean_english_verse(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""

    def _repl_plural(m: re.Match) -> str:
        suf = m.group(1)
        rep = PLURAL_OCR_MAP.get(suf.lower())
        if not rep:
            return m.group(0)
        if m.group(0)[0].isupper() and rep[0].islower():
            return rep.capitalize()
        return rep

    s = re.sub(r"\b[Pp]lural\s+([A-Za-z_]+)\b", _repl_plural, s)
    s = re.sub(r"\bfeminine\s+les\b", "females", s, flags=re.I)
    s = re.sub(r"\bfeminine\s+le\b", "female", s, flags=re.I)
    s = re.sub(r"\bfeminine\s+nine\b", "feminine", s, flags=re.I)
    s = re.sub(r"\bworshipppers\b", "worshippers", s, flags=re.I)
    s = re.sub(r"\byourthoughts\b", "your thoughts", s, flags=re.I)
    s = re.sub(r"\bandmoveable\b", "and moveable", s, flags=re.I)
    s = re.sub(r"\buswith\b", "us with", s, flags=re.I)
    s = re.sub(r"\btheimmortal\b", "the immortal", s, flags=re.I)
    s = re.sub(r"\bbeengloried\b", "been gloried", s, flags=re.I)
    s = re.sub(r"\bthrought he\b", "through the", s, flags=re.I)
    s = s.replace("*", "").replace("◊", "").replace("†", "").replace("‡", "")
    for k, v in IAST_MAP.items():
        s = s.replace(k, v)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_csv_by_sukta() -> Dict[Tuple[int, int], str]:
    if not CSV_PATH.exists():
        raise RuntimeError(f"Missing Rigveda CSV at {CSV_PATH}")

    grouped: Dict[Tuple[int, int], List[str]] = {}
    with CSV_PATH.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            m = int(row["mandala_no"])
            s = int(row["sukta_no"])
            v = int(row["verse_no"])
            en = clean_english_verse(row.get("translation") or "")
            if not en and m == 6 and s == 41 and v == 4:
                en = (
                    "Pressed is the Soma, Indra, better than the unpressed, more excellent "
                    "for the wise one to rejoice in; come to this sacrifice having surpassed all, "
                    "and fill all your powers with it."
                )
            if en:
                grouped.setdefault((m, s), []).append(en)

    return {k: "\n".join(lines) for k, lines in grouped.items()}


def clean_hindi_text(text: str) -> str:
    s = (text or "").replace("*", "").replace("◊", "").strip()
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def translate_sync(text: str, engine: str = "google") -> str:
    return ts.translate_text(text, translator=engine, from_language="en", to_language="hi")


async def translate_single_long_text(
    sem: asyncio.Semaphore,
    en: str,
    key_label: str,
) -> str:
    lines = [l.strip() for l in en.splitlines() if l.strip()]
    if not lines:
        return ""

    groups: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for ln in lines:
        if cur and cur_len + len(ln) + 1 > 1500:
            groups.append("\n".join(cur))
            cur = [ln]
            cur_len = len(ln)
        else:
            cur.append(ln)
            cur_len += len(ln) + 1
    if cur:
        groups.append("\n".join(cur))

    hi_groups: List[str] = []
    for g in groups:
        translated = None
        for attempt in range(4):
            eng = "google" if attempt < 2 else ("bing" if attempt == 2 else "alibaba")
            try:
                async with sem:
                    raw = await asyncio.to_thread(translate_sync, g, eng)
                cand = clean_hindi_text(raw)
                if cand and re.search(r"[\u0900-\u097F]", cand):
                    translated = cand
                    break
            except Exception:
                await asyncio.sleep(1.2 * (attempt + 1))

        if not translated:
            line_parts: List[str] = []
            for ln in g.splitlines():
                ln_hi = None
                for attempt in range(5):
                    eng = "google" if attempt < 3 else "bing"
                    try:
                        async with sem:
                            raw = await asyncio.to_thread(translate_sync, ln, eng)
                        cand = clean_hindi_text(raw)
                        if cand and re.search(r"[\u0900-\u097F]", cand):
                            ln_hi = cand
                            break
                    except Exception:
                        await asyncio.sleep(1.5 * (attempt + 1))
                if not ln_hi:
                    raise RuntimeError(f"Failed translating Rigveda line in {key_label}: {ln[:80]}")
                line_parts.append(ln_hi)
            translated = "\n".join(line_parts)

        hi_groups.append(translated)

    return "\n".join(hi_groups)


async def translate_batch_recursive(
    sem: asyncio.Semaphore,
    items: List[Tuple[int, str]],
) -> Dict[int, str]:
    if not items:
        return {}
    joined = DELIMITER.join(en for _, en in items)

    for attempt in range(3):
        engine = "google" if attempt < 2 else "bing"
        try:
            async with sem:
                raw_out = await asyncio.to_thread(translate_sync, joined, engine)
            if len(items) == 1:
                hi = clean_hindi_text(raw_out)
                if hi and re.search(r"[\u0900-\u097F]", hi):
                    return {items[0][0]: hi}
            else:
                parts = [p.strip() for p in re.split(r"\s*◊\s*◊\s*◊\s*", raw_out)]
                if len(parts) == len(items) and all(p and re.search(r"[\u0900-\u097F]", p) for p in parts):
                    return {items[i][0]: clean_hindi_text(parts[i]) for i in range(len(items))}
        except Exception:
            await asyncio.sleep(0.8 * (attempt + 1))

    if len(items) > 1:
        mid = len(items) // 2
        left = await translate_batch_recursive(sem, items[:mid])
        right = await translate_batch_recursive(sem, items[mid:])
        left.update(right)
        return left

    idx, en = items[0]
    hi = await translate_single_long_text(sem, en, f"idx={idx}")
    return {idx: hi}


def build_batches(items: List[Tuple[int, str]]) -> List[List[Tuple[int, str]]]:
    batches: List[List[Tuple[int, str]]] = []
    cur: List[Tuple[int, str]] = []
    cur_chars = 0
    for item in items:
        item_len = len(item[1])
        if cur and (len(cur) >= BATCH_SIZE or cur_chars + item_len + len(DELIMITER) > MAX_BATCH_CHARS):
            batches.append(cur)
            cur = []
            cur_chars = 0
        cur.append(item)
        cur_chars += item_len + len(DELIMITER)
    if cur:
        batches.append(cur)
    return batches


async def process_mandala(
    sem: asyncio.Semaphore,
    mandala_number: int,
    en_by_ms: Dict[Tuple[int, int], str],
) -> None:
    t0 = time.time()
    json_path = DATA_DIR / f"rigveda_mandala_{mandala_number}.json"
    rows: List[Dict[str, Any]] = json.loads(json_path.read_text(encoding="utf-8"))
    db_cache = load_existing_db(mandala_number)

    ready: Dict[int, Tuple[str, str]] = {}
    todo: List[Tuple[int, str]] = []
    en_list: List[str] = []

    for idx, row in enumerate(rows):
        sukta_num = int(row.get("sukta") or (idx + 1))
        en = en_by_ms[(mandala_number, sukta_num)]
        en_list.append(en)
        cached = db_cache.get(idx)
        if cached and cached[0] and cached[1] == en:
            ready[idx] = cached
        else:
            todo.append((idx, en))

    print(
        f"Mandala {mandala_number:2d}: total={len(rows)} cached={len(ready)} todo={len(todo)}",
        flush=True,
    )

    if todo:
        batches = build_batches(todo)
        for wave_start in range(0, len(batches), WAVE_BATCHES):
            wave = batches[wave_start : wave_start + WAVE_BATCHES]
            wave_results = await asyncio.gather(
                *[translate_batch_recursive(sem, b) for b in wave]
            )
            db_entries: List[Tuple[int, str, str, str]] = []
            for res in wave_results:
                for idx, hi in res.items():
                    en = en_list[idx]
                    ready[idx] = (hi, en)
                    db_entries.append((idx, hash_sanskrit(rows[idx].get("text") or ""), hi, en))
            if db_entries:
                save_mandala_to_db(mandala_number, db_entries)
            done_now = min(wave_start + len(wave), len(batches))
            print(
                f"  Mandala {mandala_number:2d} wave {done_now}/{len(batches)} saved ({len(db_entries)} rows)",
                flush=True,
            )

    sync_entries: List[Tuple[int, str, str, str]] = []
    for idx, row in enumerate(rows):
        hi, en = ready[idx]
        row["translations"] = {"hindi": hi, "english": en}
        if idx not in db_cache or db_cache[idx] != (hi, en):
            sync_entries.append((idx, hash_sanskrit(row.get("text") or ""), hi, en))

    if sync_entries:
        save_mandala_to_db(mandala_number, sync_entries)

    tmp_path = json_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(json_path)

    print(
        f"Mandala {mandala_number:2d} done in {time.time() - t0:.1f}s ({len(rows)}/{len(rows)})",
        flush=True,
    )


async def main() -> None:
    en_by_ms = load_csv_by_sukta()
    init_db()
    sem = asyncio.Semaphore(CONCURRENCY)
    for mandala_num in range(1, 11):
        await process_mandala(sem, mandala_num, en_by_ms)


if __name__ == "__main__":
    asyncio.run(main())
