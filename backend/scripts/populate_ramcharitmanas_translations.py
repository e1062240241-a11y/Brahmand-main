#!/usr/bin/env python3
"""
Populate complete Hindi and English translations for all 7 Kands (2,247 verse blocks)
of Goswami Tulsidas's Shri Ramcharitmanas into both SQLite
(backend/data/ramcharitmanas_translations.db) and the per-kand JSON files
(1_बाल_काण्ड_data.json .. 7_उत्तर_काण्ड_data.json).

English translations are aligned sequentially from the Gita Press English edition
(RamcharitmanasGitapressEnglish) using 2-column-invariant 5-gram + prefix matching
with gap recovery, and Hindi translations are generated in parallel batches with
automatic bisection and resumable SQLite checkpointing.
"""

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = (
    BACKEND_DIR
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Ramcharitmanas"
)
DB_PATH = BACKEND_DIR / "data" / "ramcharitmanas_translations.db"
GP_EN_PATH = Path(
    "/Users/Developer/.gemini/antigravity-cli/brain/4be27cd5-22bf-40ca-adca-cf27faafb582/scratch/gp_en.txt"
)

MT_SITE_PACKAGES = "/Users/Developer/.gemini/antigravity-cli/brain/9a22b62f-7b81-4aff-8730-eb9f17958dbe/scratch/mt_venv/lib/python3.14/site-packages"
if MT_SITE_PACKAGES not in sys.path and Path(MT_SITE_PACKAGES).exists():
    sys.path.insert(0, MT_SITE_PACKAGES)

import translators as ts  # noqa: E402

KAND_FILES: List[Tuple[int, str, str]] = [
    (1, "1_बाल_काण्ड_data.json", "Bala Kanda"),
    (2, "2_अयोध्या_काण्ड_data.json", "Ayodhya Kanda"),
    (3, "3_अरण्य_काण्ड_data.json", "Aranya Kanda"),
    (4, "4_किष्किन्धा_काण्ड_data.json", "Kishkindha Kanda"),
    (5, "5_सुंदर_काण्ड_data.json", "Sundara Kanda"),
    (6, "6_लंका_काण्ड_data.json", "Lanka Kanda"),
    (7, "7_उत्तर_काण्ड_data.json", "Uttara Kanda"),
]

BATCH_SIZE = 5
MAX_BATCH_CHARS = 1800
CONCURRENCY = 8
WAVE_BATCHES = 24
DELIMITER = "\n\n◊◊◊\n\n"

CONS = {
    "क": "k", "ख": "k", "ग": "g", "घ": "g", "ङ": "n",
    "च": "c", "छ": "c", "ज": "j", "झ": "j", "ञ": "n",
    "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n",
    "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n",
    "प": "p", "फ": "p", "ब": "b", "भ": "b", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "b",
    "श": "s", "ष": "s", "स": "s", "ह": "h",
    "ळ": "l", "ड़": "r", "ढ़": "r", "क़": "k", "ख़": "k", "ग़": "g", "ज़": "j", "फ़": "p",
}
VOWELS = {"अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "r", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au"}
MATRAS = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "r", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ं": "m", "ँ": "n", "ः": "h"}


def hash_verse_text(text: str) -> str:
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
            "CREATE INDEX IF NOT EXISTS idx_ramcharitmanas_text_hash ON translations(text_hash)"
        )
        conn.commit()


def load_existing_db(kand_number: int) -> Dict[int, Tuple[str, str]]:
    if not DB_PATH.exists():
        return {}
    with sqlite3.connect(str(DB_PATH), timeout=30.0) as conn:
        rows = conn.execute(
            "SELECT verse_index, hindi, english FROM translations WHERE book_number = ?",
            (kand_number,),
        ).fetchall()
    return {int(idx): (hi, en) for idx, hi, en in rows if hi and en}


def save_kand_to_db(kand_number: int, entries: List[Tuple[int, str, str, str]]) -> None:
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
            [(kand_number, idx, t_hash, hi, en, now) for idx, t_hash, hi, en in entries],
        )
        conn.commit()


def dev_to_roman_key(s: str) -> str:
    out: List[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch in CONS:
            out.append(CONS[ch])
            nxt = s[i + 1] if i + 1 < len(s) else ""
            if nxt in MATRAS:
                out.append(MATRAS[nxt])
                i += 2
                continue
            if nxt == "्":
                i += 2
                continue
            out.append("a")
        elif ch in VOWELS:
            out.append(VOWELS[ch])
        elif ch in MATRAS:
            out.append(MATRAS[ch])
        i += 1
    res = "".join(out)
    return re.sub(r"[^a-z]", "", res).replace("n", "m").replace("h", "").replace("l", "i")


def norm_roman_key(s: str) -> str:
    s = s.lower()
    s = re.sub(r"\b(cau|do|so|cham|ch|sloka|chhanda|doh|sor|chaupai)\b\.?:?", "", s)
    s = s.replace("h", "").replace("v", "b").replace("w", "b").replace("n", "m").replace("l", "i")
    return re.sub(r"[^a-z]", "", s)


def is_ocr_devanagari(s: str) -> bool:
    if sum(c in "^~|®©£§¥°<>{}[]\\_=+" for c in s) >= 1:
        return True
    if re.search(r"[A-Za-z]\d|\d[A-Za-z]", s):
        return True
    en_hits = len(
        re.findall(
            r"\b(?:the|and|that|which|with|from|his|her|their|they|who|into|upon|have|has|had|was|were|are|is|be|been|shall|will|not|for|by|to|of|in|on|as|all|my|your|our|lord|rama|sita)\b",
            s,
            re.I,
        )
    )
    if en_hits == 0:
        upper_count = sum(1 for c in s if c.isupper())
        alpha_count = sum(1 for c in s if c.isalpha())
        if alpha_count > 0 and upper_count / alpha_count > 0.22:
            return True
        if re.search(r"\b[A-Z]{2,}\b", s):
            return True
    letters = [c for c in s if c.isalpha()]
    if len(s) > 4 and len(letters) / max(len(s), 1) < 0.45:
        return True
    if not letters:
        return True
    vowels = sum(c.lower() in "aeiou" for c in letters)
    if len(letters) >= 8 and vowels / len(letters) < 0.27:
        return True
    return False


def clean_gp_english(text: str) -> str:
    s = re.sub(r"(\w)-\s+(\w)", r"\1\2", text or "")
    s = re.sub(r"\s*[—\-]?\s*\(\s*\d+(?:\s*[A-Za-z])?(?:\s*[—\-]\s*\d+(?:\s*[A-Za-z])?)?\s*\)\s*$", "", s)
    s = re.sub(r"^\s*[—\-]+\s*", "", s)
    s = s.replace("*", "").replace("◊", "").replace("†", "").replace("‡", "").replace("§", "")
    # Common DjVu OCR fixes in Gita Press Ramcharitmanas English
    s = re.sub(r"\bVan!\b", "Vani", s)
    s = re.sub(r"\bpoes\b", "poets", s)
    s = re.sub(r"\bauspiciainess\b", "auspiciousness", s)
    s = re.sub(r"\bbleneshess\b", "blessedness", s)
    s = re.sub(r"\bKumbhakarnaf\b", "Kumbhakarna", s)
    s = re.sub(r"\bValmTki\b", "Valmiki", s)
    s = re.sub(r"\bSarhskrta\b", "Sanskrit", s)
    s = re.sub(r"\bVisnu\b", "Vishnu", s)
    s = re.sub(r"\bSiva\b", "Shiva", s)
    s = re.sub(r"\bSankara\b", "Shankara", s)
    s = re.sub(r"\bsrT\b", "Sri", s)
    s = re.sub(r"\bSrT\b", "Sri", s)
    s = re.sub(r"\bslta\b", "Sita", s)
    s = re.sub(r"\bSlta\b", "Sita", s)
    s = re.sub(r"\bBhavani\b|\bBhavanf\b", "Bhavani", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def parse_descent(slice_txt: str) -> List[Dict[str, Any]]:
    lines = slice_txt.splitlines(keepends=True)
    blocks: List[Dict[str, Any]] = []
    cur_roman: List[str] = []
    cur_en: List[str] = []
    in_footnote = False
    state = "idle"
    en_ended_with_num = False
    cur_start_char = 0
    offset = 0

    def flush(end_char: int) -> None:
        nonlocal cur_roman, cur_en, en_ended_with_num, cur_start_char
        if cur_roman and cur_en:
            r_txt = " ".join(cur_roman).strip()
            e_txt = clean_gp_english(" ".join(cur_en).strip())
            if len(e_txt) >= 12:
                blocks.append(
                    {
                        "roman": r_txt,
                        "roman_key": norm_roman_key(r_txt),
                        "en": e_txt,
                        "start": cur_start_char,
                        "end": end_char,
                    }
                )
        cur_roman = []
        cur_en = []
        en_ended_with_num = False

    for raw_line in lines:
        line_start = offset
        offset += len(raw_line)
        s = raw_line.strip()
        if not s:
            if in_footnote:
                in_footnote = False
            continue
        if re.match(r"^\d{1,4}$", s):
            continue
        if re.match(r"^[\*\s]*(?:BALA|AYODHYA|ARANYA|KISKINDHA|SUNDARA|LANKA|UTTARA|BMA|AIK|SRI\s+RAMACARITAMANASA)", s, re.I) and len(s) < 55:
            continue
        if s.startswith("[PAUSE ") or s.startswith("iti srimadramacaritamanase") or s.startswith("Descent "):
            continue
        if re.match(r"^[\*†‡§$]\s+[A-Z]", s) or re.match(r"^\*\s*(?:The|This|Though|Here|In|A|An|As|See|Compare|Note|Lit\.|i\.e\.|e\.g\.)", s):
            in_footnote = True
            continue
        if in_footnote:
            continue

        is_verse_prefix = bool(re.match(r"^(?:Cau|Do|So|Cham|Ch|Sloka|Chhanda)\b[\s\.:]*$", s)) or bool(
            re.match(r"^(?:Cau|Do|So|Cham|Ch|Sloka|Chhanda)\b[\.:]+\s*[a-z]", s)
        )
        if not is_verse_prefix and is_ocr_devanagari(s):
            continue

        common_en_words = len(
            re.findall(
                r"\b(?:the|and|that|which|with|from|his|her|their|they|who|into|upon|have|has|had|was|were|are|is|be|been|shall|will|not|for|by|to|of|in|on|as|all|my|your|our)\b",
                s,
                re.I,
            )
        )
        is_roman_line = is_verse_prefix or (
            common_en_words == 0
            and not re.search(r"\(\d+(?:\s*[—\-]\s*\d+)?\)\s*$", s)
            and (
                re.search(r"\.\d+(?:\([A-Z]\))?\.\s*$", s)
                or (state == "roman" and not s[0].isupper())
                or (state == "en" and (en_ended_with_num or s[0].islower()))
            )
        )

        if is_roman_line:
            if state == "en":
                flush(line_start)
            if not cur_roman:
                cur_start_char = line_start
            state = "roman"
            cur_roman.append(s)
        else:
            if cur_roman or state == "en":
                state = "en"
                cur_en.append(s)
                en_ended_with_num = bool(re.search(r"\(\d+(?:\s*[—\-]\s*\d+)?\)\s*$", s))

    flush(offset)
    return blocks


def kgrams(s: str, k: int = 5) -> set:
    if len(s) < k:
        return {s} if s else set()
    return {s[i : i + k] for i in range(len(s) - k + 1)}


def score_pair(j_key: str, j_grams: set, comb_key: str) -> float:
    pref = SequenceMatcher(None, j_key[:40], comb_key[:40]).ratio()
    c_grams = kgrams(comb_key, 5)
    jacc = len(j_grams & c_grams) / max(len(j_grams | c_grams), 1)
    return 0.45 * pref + 0.55 * jacc


def extract_english_prose_from_slice(slice_txt: str) -> str:
    prose: List[str] = []
    in_footnote = False
    for raw in slice_txt.splitlines():
        s = raw.strip()
        if not s:
            in_footnote = False
            continue
        if re.match(r"^\d{1,4}$", s):
            continue
        if re.match(r"^[\*\s]*(?:BALA|AYODHYA|ARANYA|KISKINDHA|SUNDARA|LANKA|UTTARA|BMA|AIK|SRI\s+RAMACARITAMANASA)", s, re.I) and len(s) < 55:
            continue
        if s.startswith("[PAUSE ") or s.startswith("iti srimadramacaritamanase") or s.startswith("Descent "):
            continue
        if re.match(r"^[\*†‡§$]\s+[A-Z]", s) or re.match(r"^\*\s*(?:The|This|Though|Here|In|A|An|As|See|Compare|Note|Lit\.|i\.e\.|e\.g\.)", s):
            in_footnote = True
            continue
        if in_footnote or is_ocr_devanagari(s):
            continue
        common_en_words = len(
            re.findall(
                r"\b(?:the|and|that|which|with|from|his|her|their|they|who|into|upon|have|has|had|was|were|are|is|be|been|shall|will|not|for|by|to|of|in|on|as|all|my|your|our)\b",
                s,
                re.I,
            )
        )
        if common_en_words >= 2 or re.search(r"\(\d+(?:\s*[—\-]\s*\d+)?\)\s*$", s):
            prose.append(s)
    return clean_gp_english(" ".join(prose))


def align_kand_english(jrows: List[Dict[str, Any]], slice_txt: str) -> List[str]:
    gp_blocks = parse_descent(slice_txt)
    g_ptr = 0
    matched_spans: List[Optional[Tuple[int, int]]] = [None] * len(jrows)

    for j_idx, row in enumerate(jrows):
        j_key = dev_to_roman_key(row["content"])
        j_grams = kgrams(j_key, 5)
        best = None
        for start_g in range(max(0, g_ptr), min(len(gp_blocks), g_ptr + 8)):
            comb_key = ""
            for end_g in range(start_g + 1, min(len(gp_blocks) + 1, start_g + 11)):
                comb_key += gp_blocks[end_g - 1]["roman_key"]
                ratio_len = len(comb_key) / max(len(j_key), 1)
                if ratio_len > 2.2:
                    break
                if ratio_len < 0.45 and end_g < start_g + 10:
                    continue
                sc = score_pair(j_key, j_grams, comb_key)
                if best is None or sc > best[0]:
                    best = (sc, start_g, end_g)
                if sc > 0.72 and ratio_len >= 0.80:
                    break
        if best and best[0] >= 0.42:
            matched_spans[j_idx] = (best[1], best[2])
            g_ptr = best[2]
        else:
            for start_g in range(max(0, g_ptr), min(len(gp_blocks), g_ptr + 50)):
                comb_key = ""
                for end_g in range(start_g + 1, min(len(gp_blocks) + 1, start_g + 10)):
                    comb_key += gp_blocks[end_g - 1]["roman_key"]
                    ratio_len = len(comb_key) / max(len(j_key), 1)
                    if ratio_len > 2.2:
                        break
                    sc = score_pair(j_key, j_grams, comb_key)
                    if sc >= 0.45:
                        matched_spans[j_idx] = (start_g, end_g)
                        g_ptr = end_g
                        break
                if matched_spans[j_idx] is not None:
                    break

    # Recover any sandwiched gaps from neighboring gp_blocks or raw slice_txt span
    out_english: List[str] = [""] * len(jrows)
    for j_idx in range(len(jrows)):
        sp = matched_spans[j_idx]
        if sp is not None:
            out_english[j_idx] = clean_gp_english(
                " ".join(gp_blocks[i]["en"] for i in range(sp[0], sp[1]))
            )
            continue

        left_end_g = 0
        left_char = 0
        for l_idx in range(j_idx - 1, -1, -1):
            if matched_spans[l_idx] is not None:
                left_end_g = matched_spans[l_idx][1]
                left_char = gp_blocks[left_end_g - 1]["end"]
                break

        right_start_g = len(gp_blocks)
        right_char = len(slice_txt)
        for r_idx in range(j_idx + 1, len(jrows)):
            if matched_spans[r_idx] is not None:
                right_start_g = matched_spans[r_idx][0]
                right_char = gp_blocks[right_start_g]["start"]
                break

        if left_end_g < right_start_g:
            out_english[j_idx] = clean_gp_english(
                " ".join(gp_blocks[i]["en"] for i in range(left_end_g, right_start_g))
            )
        else:
            recovered = extract_english_prose_from_slice(slice_txt[left_char:right_char])
            out_english[j_idx] = recovered

    # Fallback MT from Bing only if any block still had empty English after gap recovery
    for j_idx, en in enumerate(out_english):
        if not en:
            raw_txt = (jrows[j_idx].get("content") or "").strip()
            if raw_txt:
                en_fb = ts.translate_text(raw_txt, translator="bing", from_language="hi", to_language="en")
                out_english[j_idx] = clean_gp_english(en_fb)

    return out_english


def translate_sync(text: str, engine: str = "google") -> str:
    return ts.translate_text(text, translator=engine, from_language="en", to_language="hi")


def clean_hindi_text(text: str) -> str:
    s = (text or "").replace("*", "").replace("◊", "").strip()
    s = re.sub(r"\s+", " ", s)
    return s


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

    # Final single-item fallback across engines + sentence-splitting with backoff
    idx, en = items[0]
    for retry_round in range(4):
        for eng in ("google", "bing", "alibaba"):
            try:
                async with sem:
                    raw_out = await asyncio.to_thread(translate_sync, en, eng)
                hi = clean_hindi_text(raw_out)
                if hi and re.search(r"[\u0900-\u097F]", hi):
                    return {idx: hi}
            except Exception:
                await asyncio.sleep(1.5 * (retry_round + 1))

    # Sentence-chunk fallback for extra-long blocks
    sents = re.split(r"(?<=[.!?])\s+", en)
    if len(sents) > 1:
        hi_parts: List[str] = []
        for s in sents:
            if not s.strip():
                continue
            part_hi = None
            for retry_round in range(5):
                for eng in ("google", "bing"):
                    try:
                        async with sem:
                            raw_out = await asyncio.to_thread(translate_sync, s, eng)
                        cand = clean_hindi_text(raw_out)
                        if cand and re.search(r"[\u0900-\u097F]", cand):
                            part_hi = cand
                            break
                    except Exception:
                        await asyncio.sleep(1.5 * (retry_round + 1))
                if part_hi:
                    break
            if not part_hi:
                raise RuntimeError(f"Failed translating sentence in idx={idx}: {s[:80]}")
            hi_parts.append(part_hi)
        return {idx: " ".join(hi_parts)}

    raise RuntimeError(f"Failed translating Ramcharitmanas idx={idx}: {en[:80]}")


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


async def process_kand(
    sem: asyncio.Semaphore,
    kand_number: int,
    filename: str,
    kand_name: str,
    slice_txt: str,
) -> None:
    t0 = time.time()
    json_path = DATA_DIR / filename
    rows: List[Dict[str, Any]] = json.loads(json_path.read_text(encoding="utf-8"))
    en_list = align_kand_english(rows, slice_txt)
    db_cache = load_existing_db(kand_number)

    ready: Dict[int, Tuple[str, str]] = {}
    todo: List[Tuple[int, str]] = []

    for idx, row in enumerate(rows):
        en = en_list[idx]
        cached = db_cache.get(idx)
        if cached and cached[0] and cached[1] == en and re.search(r"[\u0900-\u097F]", cached[0]):
            ready[idx] = cached
        else:
            todo.append((idx, en))

    print(f"Kand {kand_number} ({kand_name}): total={len(rows)} cached={len(ready)} todo={len(todo)}")

    if todo:
        batches = build_batches(todo)
        for wave_start in range(0, len(batches), WAVE_BATCHES):
            wave = batches[wave_start : wave_start + WAVE_BATCHES]
            wave_results = await asyncio.gather(*[translate_batch_recursive(sem, b) for b in wave])
            db_entries: List[Tuple[int, str, str, str]] = []
            for res in wave_results:
                for idx, hi in res.items():
                    en = en_list[idx]
                    ready[idx] = (hi, en)
                    db_entries.append((idx, hash_verse_text(rows[idx].get("content") or ""), hi, en))
            if db_entries:
                save_kand_to_db(kand_number, db_entries)
            done_now = min(wave_start + len(wave), len(batches))
            print(f"  Kand {kand_number} wave {done_now}/{len(batches)} saved ({len(db_entries)} rows)")

    sync_entries: List[Tuple[int, str, str, str]] = []
    for idx, row in enumerate(rows):
        hi, en = ready[idx]
        row["translations"] = {"hindi": hi, "english": en}
        if idx not in db_cache or db_cache[idx] != (hi, en):
            sync_entries.append((idx, hash_verse_text(row.get("content") or ""), hi, en))

    if sync_entries:
        save_kand_to_db(kand_number, sync_entries)

    tmp_path = json_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(json_path)

    print(f"Kand {kand_number} ({kand_name}) done in {time.time() - t0:.1f}s | {len(rows)}/{len(rows)}")


async def main() -> None:
    if not GP_EN_PATH.exists():
        raise RuntimeError(f"Missing Gita Press English source at {GP_EN_PATH}")
    en_txt = GP_EN_PATH.read_text(encoding="utf-8", errors="replace")
    desc_starts = [m.start() for m in re.finditer(r"Descent\s+(?:One|Two|Three|Four|Five|Six|Seven)\b", en_txt, re.I)]
    assert len(desc_starts) == 7, f"Expected 7 Descents, found {len(desc_starts)}"

    init_db()
    sem = asyncio.Semaphore(CONCURRENCY)
    for idx_k, (kand_number, filename, kand_name) in enumerate(KAND_FILES):
        s_pos = desc_starts[idx_k]
        e_pos = desc_starts[idx_k + 1] if idx_k + 1 < len(desc_starts) else len(en_txt)
        await process_kand(sem, kand_number, filename, kand_name, en_txt[s_pos:e_pos])


if __name__ == "__main__":
    asyncio.run(main())
