#!/usr/bin/env python3
"""
Populate complete Hindi and English translations for all 7 Kandas (22,742 shlokas)
of the Valmiki Ramayana into both SQLite (backend/data/ramayan_translations.db) and
the per-kaanda JSON files (1_balakanda.json .. 7_uttarakanda.json).

English translations are aligned from scholarly datasets (JDhruv14/Ramayana,
Ashutosh-Vijay/Valmiki_Ramayan_Dataset, and Gita Press Valmiki Ramayana), with
passage-grounded alignment for split/merged verse boundaries, and Hindi translations
are generated in parallel batches with automatic bisection and resumable SQLite
checkpointing.
"""

import asyncio
import csv
import hashlib
import json
import os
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
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita ValmikiRamayana"
)
DB_PATH = BACKEND_DIR / "data" / "ramayan_translations.db"
SCRATCH_DIR = Path(
    "/Users/Developer/.gemini/antigravity-cli/brain/9a22b62f-7b81-4aff-8730-eb9f17958dbe/scratch"
)
CSV_PATH = SCRATCH_DIR / "ramayana_data.csv"
ASH_PATH = SCRATCH_DIR / "ashutosh_ramayan.json"
GP_DIR = SCRATCH_DIR / "gitapress"

KAANDA_FILES: List[Tuple[int, str, str, str]] = [
    (1, "1_balakanda.json", "balakanda", "Valmiki_Ramayan_Balakanda.json"),
    (2, "2_ayodhyakanda.json", "ayodhyakanda", "Valmiki_Ramayan_ayodhyakanda.json"),
    (3, "3_aranyakanda.json", "aranyakanda", "Valmiki_Ramayan_Aranyakanda.json"),
    (4, "4_kishkindhakanda.json", "kishkindhakanda", "Valmiki_Ramayan_Kishkindhakanda.json"),
    (5, "5_sundarakanda.json", "sundarakanda", "Valmiki_Ramayan_Sundarakanda.json"),
    (6, "6_yudhhakanda.json", "yuddhakanda", "Valmiki_Ramayan_Yuddhakanda.json"),
    (7, "7_uttarakanda.json", "uttarakanda", "Valmiki_Ramayan_Uttarakanda.json"),
]

KAANDA_ENGLISH_NAMES = {
    1: "Bala Kanda",
    2: "Ayodhya Kanda",
    3: "Aranya Kanda",
    4: "Kishkindha Kanda",
    5: "Sundara Kanda",
    6: "Yuddha Kanda",
    7: "Uttara Kanda",
}

BATCH_SIZE = 10
MAX_BATCH_CHARS = 940
CONCURRENCY = 12
WAVE_BATCHES = 30
DELIMITER = "\n\n◊◊◊\n\n"
_cooldown_lock = asyncio.Lock()
_cooldown_until = 0.0

MT_SITE_PACKAGES = "/Users/Developer/.gemini/antigravity-cli/brain/9a22b62f-7b81-4aff-8730-eb9f17958dbe/scratch/mt_venv/lib/python3.14/site-packages"
if MT_SITE_PACKAGES not in sys.path and Path(MT_SITE_PACKAGES).exists():
    sys.path.insert(0, MT_SITE_PACKAGES)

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


def load_env() -> None:
    env_path = BACKEND_DIR / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def clean_iast_for_mt(text: str) -> str:
    s = (text or "").strip()
    # Strip redundant single/two-word IAST/Sanskrit glosses in parentheses e.g. "(Nārada)", "(mahāmuni)"
    s = re.sub(r"\s*\([A-Za-zĀāĪīŪūṚṛṜṝḶḷṄṅÑñṬṭḌḍṆṇŚśṢṣḤḥṀṁṂṃ\-]{2,28}\)", "", s)
    s = s.replace("Viśvāmitra", "Vishwamitra").replace("Viśvamitra", "Vishwamitra")
    s = s.replace("Vasiṣṭha", "Vasishtha").replace("Daśaratha", "Dasharatha")
    s = s.replace("Kauśalyā", "Kausalya").replace("Kausalyā", "Kausalya")
    s = s.replace("Lakṣmaṇa", "Lakshmana").replace("Śatrughna", "Shatrughna")
    s = s.replace("Sugrīva", "Sugriva").replace("Vibhīṣaṇa", "Vibhishana").replace("Bibhīṣaṇa", "Vibhishana")
    s = s.replace("Śrī", "Shri").replace("Śiva", "Shiva").replace("Viṣṇu", "Vishnu")
    s = s.replace("office of Regent", "office of Crown Prince")
    for k, v in IAST_DIGRAPHS:
        s = s.replace(k, v)
    for k, v in IAST_MAP.items():
        s = s.replace(k, v)
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").strip()


def clean_english_text(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    s = s.replace("\r\n", " ").replace("\n", " ")
    # Strip surrounding quotes from Gita Press excerpts
    s = s.strip("“”\"' ")
    # Strip trailing verse numbers like "(16)" or "(19—22)" or "(19-22)"
    s = re.sub(r"\s*\(\s*\d+(?:\s*[-–—]\s*\d+)?\s*\)\s*\.?\s*$", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def clean_hindi_text(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    s = s.replace("वाल्मिकी", "वाल्मीकि").replace("बाल्मिकी", "वाल्मीकि")
    s = s.replace("कैकयी", "कैकेयी").replace("सुग्रिव", "सुग्रीव")
    s = s.replace("रीजेंट", "युवराज")
    s = re.sub(r"(?<!\S)रामा(?=[,।\.\s!?]|$)", "राम", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def norm_sa_sandhi(s: str) -> str:
    s = re.sub(r"\[[^\]]+\]", "", s or "")
    s = s.replace("ॊ", "ो").replace("ॆ", "े").replace("ॐ", "")
    s = (
        s.replace("ः", "")
        .replace("ं", "न")
        .replace("ङ्", "न")
        .replace("ञ्", "न")
        .replace("ण्", "न")
        .replace("न्", "न")
        .replace("म्", "न")
    )
    s = s.replace("ङ", "न").replace("ञ", "न").replace("ण", "न").replace("म", "न")
    s = re.sub(r"[^\u0900-\u097F]", "", s)
    s = re.sub(r"[।॥०-९\u094D\u0902\u0903\u093D]", "", s)
    s = s.replace("द", "त").replace("श", "स").replace("ष", "स")
    s = s.replace("्या", "िआ").replace("्य", "िअ").replace("्व", "ुअ").replace("वा", "ुआ")
    return s


def split_lines_norm(s: str) -> List[str]:
    return [norm_sa_sandhi(p) for p in re.split(r"[।॥\n]+", s or "") if len(norm_sa_sandhi(p)) >= 10]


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
            "CREATE INDEX IF NOT EXISTS idx_ramayan_text_hash ON translations(text_hash)"
        )
        conn.commit()
    finally:
        conn.close()


def load_existing_db(kaanda_number: int) -> Dict[int, Tuple[str, str]]:
    if not DB_PATH.exists():
        return {}
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    try:
        rows = conn.execute(
            "SELECT verse_index, hindi, english FROM translations WHERE book_number = ?",
            (kaanda_number,),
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


def save_kaanda_to_db(kaanda_number: int, entries: List[Tuple[int, str, str, str]]) -> None:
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
            [(kaanda_number, idx, th, hi, en, now) for idx, th, hi, en in entries],
        )
        conn.commit()
    finally:
        conn.close()


def align_kaanda_english(
    jrows: List[Dict[str, Any]],
    kkey: str,
    ash_by_kanda: List[Dict[str, Any]],
    csv_by_kanda: List[Dict[str, str]],
    gp_rows: List[Dict[str, Any]],
    skip_indices: Optional[set] = None,
) -> Tuple[List[str], Dict[int, Dict[str, Any]]]:
    """
    Align scholarly English translations to ValmikiRamayana rows.
    Returns (exact_en_list, block_context_map) where block_context_map maps
    unmatched/split row indices to passage reference info for precise splitting.
    """
    # Build per-sarga reference pools
    # Priority for exact 1:1 matches: csv (0) -> ash single (1) -> gp single (2)
    by_s: Dict[int, List[Tuple[str, str, int, int, bool, str, str]]] = {}
    by_sarg_shloka: Dict[Tuple[str, int, int], Tuple[str, str]] = {}

    for r in csv_by_kanda:
        exp = clean_english_text(r.get("translation") or "")
        if not exp:
            continue
        s = int(r["sarga"])
        sh = int(r["shloka_no"])
        nt = norm_sa_sandhi(r.get("shloka") or "")
        by_s.setdefault(s, []).append((nt, "csv", s, sh, True, exp, ""))
        by_sarg_shloka[("csv", s, sh)] = (nt, exp)

    for r in ash_by_kanda:
        exp = clean_english_text(r.get("explanation") or "")
        if not exp:
            continue
        s = int(r["sarga"])
        sh = int(r["shloka"])
        raw_sa = r.get("shloka_text") or ""
        # Detect merged multi-shloka Ashutosh entries (contain >=2 danda markers like ।।1.1.19।। ... ।।1.1.20।।)
        marker_count = len(re.findall(r"।।\s*\d+\.\d+\.\d+\s*।।", raw_sa))
        single = marker_count <= 1
        nt = norm_sa_sandhi(raw_sa)
        word_gloss = (r.get("translation") or "").strip()
        by_s.setdefault(s, []).append((nt, "ash", s, sh, single, exp, word_gloss))
        by_sarg_shloka[("ash", s, sh)] = (nt, exp)

    for r in gp_rows:
        st = r.get("shloka_text") or ""
        exp = clean_english_text(r.get("explanation") or "")
        if not st.strip() or not exp:
            continue
        s = int(r.get("sarga") or 0)
        sh_start = int(r.get("shloka_start") or 0)
        sh_end = int(r.get("shloka_end") or 0)
        single = sh_start == sh_end and sh_start > 0
        nt = norm_sa_sandhi(st)
        by_s.setdefault(s, []).append((nt, "gp", s, sh_start, single, exp, ""))
        if single:
            by_sarg_shloka[("gp", s, sh_start)] = (nt, exp)

    exact_en = [""] * len(jrows)
    block_ctx: Dict[int, Dict[str, Any]] = {}

    for idx, row in enumerate(jrows):
        if skip_indices and idx in skip_indices:
            continue
        jn = norm_sa_sandhi(row.get("text") or "")
        s = int(row.get("sarg") or 0)
        sh = int(row.get("shloka") or 0)

        cands: List[Tuple[str, str, int, int, bool, str, str]] = []
        for ds in (0, -1, 1, -2, 2, -3, 3, -4, 4):
            cands.extend(by_s.get(s + ds, []))

        best_score = 0.0
        best_exp = ""
        best_src_prio = 99
        prio_map = {"csv": 0, "ash": 1, "gp": 2}

        for pt, src, ps, psh, single, exp, _ in cands:
            if not single and len(pt) > len(jn) * 1.40:
                continue
            if abs(len(jn) - len(pt)) > max(len(jn), len(pt), 1) * 0.40:
                continue
            sm = SequenceMatcher(None, jn, pt)
            if sm.real_quick_ratio() < 0.74 or sm.quick_ratio() < 0.74:
                continue
            ratio = sm.ratio()
            # Bonus if exact same sarga & shloka
            if ps == s and psh == sh:
                ratio += 0.04
            prio = prio_map[src]
            if ratio >= 0.78:
                if ratio > best_score + 0.03 or (abs(ratio - best_score) <= 0.03 and prio < best_src_prio):
                    best_score = ratio
                    best_exp = exp
                    best_src_prio = prio
                if ratio >= 0.94 and prio == 0:
                    break

        # Secondary check for same (sarg, shloka) with OCR typo in source JSON (threshold >= 0.65)
        if not best_exp:
            for src in ("csv", "ash", "gp"):
                hit = by_sarg_shloka.get((src, s, sh))
                if hit:
                    pt, exp = hit
                    if abs(len(jn) - len(pt)) <= max(len(jn), len(pt), 1) * 0.35:
                        if SequenceMatcher(None, jn, pt).ratio() >= 0.65:
                            best_exp = exp
                            break

        if best_exp:
            exact_en[idx] = best_exp
            continue

        # Collect passage references covering either half-line of this shloka
        lines = split_lines_norm(row.get("text") or "")
        passages: List[str] = []
        glosses: List[str] = []
        seen_p: set[str] = set()

        for ln in lines:
            for pt, src, ps, psh, single, exp, gloss in cands:
                if ln[:12] in pt or ln[-12:] in pt:
                    if exp not in seen_p:
                        seen_p.add(exp)
                        passages.append(exp)
                    if gloss and gloss not in glosses:
                        glosses.append(gloss)

        # If lines didn't match substring, fallback to neighboring shlokas in same sarg
        if not passages:
            for ds_sh in (sh - 1, sh, sh + 1):
                for src in ("ash", "gp", "csv"):
                    hit = by_sarg_shloka.get((src, s, ds_sh))
                    if hit and hit[1] not in seen_p:
                        seen_p.add(hit[1])
                        passages.append(hit[1])

        block_ctx[idx] = {
            "sarg": s,
            "shloka": sh,
            "text": (row.get("text") or "").strip(),
            "passages": passages[:3],
            "gloss": " | ".join(glosses[:2]),
        }

    return exact_en, block_ctx


async def align_split_batch_openrouter(
    client: httpx.AsyncClient,
    kaanda_number: int,
    items: List[Tuple[int, Dict[str, Any]]],
    model: str = "openai/gpt-4o-mini",
) -> Dict[int, Tuple[str, str]]:
    """
    Use LLM grounded with scholarly passage references to split/align Hindi & English
    for verses whose line boundaries span GitaPress/Ashutosh shloka boundaries.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return {}

    kaanda_name = KAANDA_ENGLISH_NAMES[kaanda_number]
    payload = [
        {
            "id": idx,
            "sarg": ctx["sarg"],
            "sanskrit": ctx["text"],
            "reference_english": " || ".join(ctx["passages"]),
            **({"word_gloss": ctx["gloss"]} if ctx.get("gloss") else {}),
        }
        for idx, ctx in items
    ]

    prompt = (
        f"You are an expert Sanskrit scholar aligning Valmiki Ramayana ({kaanda_name}) verses.\n"
        "Each entry has a `sanskrit` verse (which may start or end mid-sentence across shloka breaks) and `reference_english` (scholarly translation covering that passage).\n"
        "For EACH `id`, return:\n"
        "1. `english`: A clear, accurate, natural English translation matching ONLY that entry's `sanskrit` text, strictly grounded in `reference_english` / `word_gloss` (never invent or misread words; use natural terms like 'subjects/citizens' for prakriti, 'crown prince/heir apparent' for yauvarajya).\n"
        "2. `hindi`: A clear, faithful, natural modern Hindi translation in Devanagari of that exact verse (avoid English loanwords).\n"
        "Return ONLY valid JSON: {\"translations\":[{\"id\":0,\"english\":\"...\",\"hindi\":\"...\"}]}\n"
        f"Input:\n{json.dumps(payload, ensure_ascii=False)}"
    )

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
            "temperature": 0.1,
        },
        timeout=60.0,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"OpenRouter HTTP {resp.status_code}: {resp.text[:200]}")

    raw = resp.json()["choices"][0]["message"]["content"].strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    data = json.loads(raw)
    rows = data.get("translations") if isinstance(data, dict) else data
    out: Dict[int, Tuple[str, str]] = {}
    if isinstance(rows, list):
        for r in rows:
            if not isinstance(r, dict) or r.get("id") is None:
                continue
            vid = int(r["id"])
            en = clean_english_text(str(r.get("english") or ""))
            hi = clean_hindi_text(str(r.get("hindi") or ""))
            if en and hi and re.search(r"[\u0900-\u097F]", hi):
                out[vid] = (hi, en)
    return out


async def mt_translate(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    text: str,
    sl: str,
    tl: str,
) -> str:
    import translators as ts

    for attempt in range(6):
        try:
            async with sem:
                res = await asyncio.to_thread(
                    ts.translate_text,
                    text,
                    translator="bing",
                    from_language=sl,
                    to_language=tl,
                )
            if res and str(res).strip():
                return str(res).strip()
        except Exception as exc:
            if attempt >= 3:
                try:
                    async with sem:
                        res = await asyncio.to_thread(
                            ts.translate_text,
                            text,
                            translator="alibaba",
                            from_language=sl,
                            to_language=tl,
                        )
                    if res and str(res).strip():
                        return str(res).strip()
                except Exception:
                    pass
            if attempt == 5:
                raise RuntimeError(f"MT failed after retries: {exc}") from exc
            await asyncio.sleep(min(15.0, 1.5 * (attempt + 1)))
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
        # Truncate overly long single passage safely if needed
        if len(text) > 950:
            chunks = [text[i : i + 900] for i in range(0, len(text), 900)]
            parts_out = [await mt_translate(client, sem, ch, sl, tl) for ch in chunks]
            return {idx: " ".join(parts_out).strip()}
        translated = await mt_translate(client, sem, text, sl, tl)
        return {idx: translated}

    joined = DELIMITER.join(text for _, text in items)
    if len(joined) > MAX_BATCH_CHARS:
        mid = len(items) // 2
        left = await translate_batch_recursive(client, sem, items[:mid], sl, tl)
        right = await translate_batch_recursive(client, sem, items[mid:], sl, tl)
        left.update(right)
        return left

    translated_joined = await mt_translate(client, sem, joined, sl, tl)
    parts = [p.strip() for p in translated_joined.split("◊◊◊")]

    if len(parts) == len(items) and all(parts):
        return {idx: part for (idx, _), part in zip(items, parts)}

    mid = len(items) // 2
    left = await translate_batch_recursive(client, sem, items[:mid], sl, tl)
    right = await translate_batch_recursive(client, sem, items[mid:], sl, tl)
    left.update(right)
    return left


def make_char_batches(items: List[Tuple[int, str]]) -> List[List[Tuple[int, str]]]:
    batches: List[List[Tuple[int, str]]] = []
    cur: List[Tuple[int, str]] = []
    cur_len = 0
    for idx, txt in items:
        add_len = len(txt) + (len(DELIMITER) if cur else 0)
        if cur and (len(cur) >= BATCH_SIZE or cur_len + add_len > MAX_BATCH_CHARS):
            batches.append(cur)
            cur = [(idx, txt)]
            cur_len = len(txt)
        else:
            cur.append((idx, txt))
            cur_len += add_len
    if cur:
        batches.append(cur)
    return batches


async def process_kaanda(
    kaanda_number: int,
    json_path: Path,
    kkey: str,
    gp_path: Path,
    ash_by_kanda: List[Dict[str, Any]],
    csv_by_kanda: List[Dict[str, str]],
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    openrouter_state: Dict[str, bool],
) -> None:
    t0 = time.time()
    with json_path.open("r", encoding="utf-8") as f:
        jrows: List[Dict[str, Any]] = json.load(f)
    with gp_path.open("r", encoding="utf-8") as f:
        gp_rows: List[Dict[str, Any]] = json.load(f)

    existing_db = load_existing_db(kaanda_number)
    exact_en, block_ctx = align_kaanda_english(
        jrows, kkey, ash_by_kanda, csv_by_kanda, gp_rows, skip_indices=set(existing_db.keys())
    )

    final_en: List[str] = [""] * len(jrows)
    final_hi: List[str] = [""] * len(jrows)

    split_items: List[Tuple[int, Dict[str, Any]]] = []
    for idx, row in enumerate(jrows):
        if idx in existing_db:
            hi, en = existing_db[idx]
            final_hi[idx] = hi
            final_en[idx] = en
            continue
        if exact_en[idx]:
            final_en[idx] = exact_en[idx]
        else:
            split_items.append((idx, block_ctx[idx]))

    # Step 2: Handle split/merged boundary verses via passage-grounded OpenRouter when available
    fallback_sa_items: List[Tuple[int, str]] = []
    if split_items:
        with_passages = [(idx, ctx) for idx, ctx in split_items if ctx["passages"]]
        without_passages = [(idx, ctx) for idx, ctx in split_items if not ctx["passages"]]
        print(
            f"  Kaanda {kaanda_number}: exact={len(jrows)-len(split_items)-len(existing_db)} "
            f"split_with_ref={len(with_passages)} no_ref={len(without_passages)}",
            flush=True,
        )

        all_llm_targets = with_passages + without_passages
        if openrouter_state.get("enabled", True) and all_llm_targets:
            llm_sem = asyncio.Semaphore(5)
            llm_batches = [
                all_llm_targets[start : start + 24]
                for start in range(0, len(all_llm_targets), 24)
            ]

            async def _run_llm_batch(batch: List[Tuple[int, Dict[str, Any]]]) -> Tuple[List[Tuple[int, Dict[str, Any]]], Dict[int, Tuple[str, str]], Optional[str]]:
                async with llm_sem:
                    try:
                        res = await align_split_batch_openrouter(client, kaanda_number, batch)
                        return batch, res, None
                    except Exception as exc:
                        return batch, {}, str(exc)

            for w_start in range(0, len(llm_batches), 10):
                if not openrouter_state.get("enabled", True):
                    break
                wave = llm_batches[w_start : w_start + 10]
                wave_results = await asyncio.gather(*(_run_llm_batch(b) for b in wave))
                db_entries: List[Tuple[int, str, str, str]] = []
                for batch, res, err in wave_results:
                    if err:
                        print(f"    [OpenRouter split chunk err] {err[:160]}", flush=True)
                        if "402" in err or "credits" in err.lower():
                            openrouter_state["enabled"] = False
                        continue
                    for idx, ctx in batch:
                        if idx in res:
                            hi, en = res[idx]
                            final_hi[idx] = hi
                            final_en[idx] = en
                            db_entries.append((idx, hash_sanskrit(ctx["text"]), hi, en))
                if db_entries:
                    save_kaanda_to_db(kaanda_number, db_entries)
            done_waves = min(w_start + WAVE_BATCHES, len(batches))
            print(
                f"    Kaanda {kaanda_number} wave {done_waves}/{len(batches)} saved ({len(db_entries)} rows)",
                flush=True,
            )

        # Fallback for any split/uncovered items not resolved by OpenRouter
        for idx, ctx in all_llm_targets:
            if final_en[idx]:
                continue
            if ctx["passages"]:
                final_en[idx] = clean_english_text(ctx["passages"][0])
            else:
                clean_sa = re.sub(r"॥[\d\-\.\s]+॥", "", ctx["text"]).replace("ॊ", "ो").replace("ॆ", "े").strip()
                if clean_sa:
                    fallback_sa_items.append((idx, clean_sa))

    if fallback_sa_items:
        print(f"  Kaanda {kaanda_number}: translating {len(fallback_sa_items)} fallback Sanskrit->English...", flush=True)
        for start in range(0, len(fallback_sa_items), 15):
            chunk = fallback_sa_items[start : start + 15]
            res_en = await translate_batch_recursive(client, sem, chunk, "sa", "en")
            for idx, en_val in res_en.items():
                final_en[idx] = clean_english_text(en_val)

    # Step 3: Translate remaining English -> Hindi in parallel batches
    need_hi: List[Tuple[int, str]] = []
    for idx in range(len(jrows)):
        if final_hi[idx]:
            continue
        en_text = final_en[idx]
        if en_text:
            mt_input = clean_iast_for_mt(en_text) or en_text
            need_hi.append((idx, mt_input))

    if need_hi:
        print(f"  Kaanda {kaanda_number}: translating {len(need_hi)} English->Hindi verses...", flush=True)
        batches = make_char_batches(need_hi)
        for w_start in range(0, len(batches), WAVE_BATCHES):
            wave = batches[w_start : w_start + WAVE_BATCHES]
            results = await asyncio.gather(
                *(translate_batch_recursive(client, sem, b, "en", "hi") for b in wave)
            )
            db_entries: List[Tuple[int, str, str, str]] = []
            for res_map in results:
                for idx, hi_val in res_map.items():
                    hi_clean = clean_hindi_text(hi_val)
                    final_hi[idx] = hi_clean
                    db_entries.append(
                        (
                            idx,
                            hash_sanskrit(jrows[idx].get("text", "")),
                            hi_clean,
                            final_en[idx],
                        )
                    )
            save_kaanda_to_db(kaanda_number, db_entries)
            done_waves = min(w_start + WAVE_BATCHES, len(batches))
            print(
                f"    Kaanda {kaanda_number} wave {done_waves}/{len(batches)} saved ({len(db_entries)} rows)",
                flush=True,
            )
    else:
        db_entries = [
            (idx, hash_sanskrit(jrows[idx].get("text", "")), final_hi[idx], final_en[idx])
            for idx in range(len(jrows))
            if final_hi[idx] and final_en[idx] and idx not in existing_db
        ]
        if db_entries:
            save_kaanda_to_db(kaanda_number, db_entries)
            done_waves = min(w_start + WAVE_BATCHES, len(batches))
            print(
                f"    Kaanda {kaanda_number} wave {done_waves}/{len(batches)} saved ({len(db_entries)} rows)",
                flush=True,
            )

    # Update JSON file with translations
    for idx, row in enumerate(jrows):
        row["translations"] = {
            "hindi": final_hi[idx],
            "english": final_en[idx],
        }

    tmp_path = json_path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(jrows, f, ensure_ascii=False)
    tmp_path.replace(json_path)

    hi_count = sum(1 for x in final_hi if x)
    en_count = sum(1 for x in final_en if x)
    print(
        f"Kaanda {kaanda_number} done in {time.time() - t0:.1f}s | "
        f"total={len(jrows)} hi={hi_count} en={en_count}",
        flush=True,
    )


async def main() -> None:
    load_env()
    init_db()

    with CSV_PATH.open("r", encoding="utf-8-sig") as f:
        csv_all = list(csv.DictReader(f))
    with ASH_PATH.open("r", encoding="utf-8") as f:
        ash_all = json.load(f)

    csv_by_k: Dict[str, List[Dict[str, str]]] = {}
    for row in csv_all:
        k = (row.get("kanda") or "").lower().replace(" ", "")
        csv_by_k.setdefault(k, []).append(row)

    ash_by_k: Dict[str, List[Dict[str, Any]]] = {}
    for row in ash_all:
        k = (row.get("kanda") or "").lower().replace(" ", "")
        ash_by_k.setdefault(k, []).append(row)

    only_kaandas = {int(a) for a in sys.argv[1:] if a.isdigit()}
    sem = asyncio.Semaphore(CONCURRENCY)
    openrouter_state = {"enabled": os.environ.get("RAMAYAN_USE_OPENROUTER", "") == "1"}

    async with httpx.AsyncClient(timeout=30.0) as client:
        for kaanda_num, jname, kkey, gname in KAANDA_FILES:
            if only_kaandas and kaanda_num not in only_kaandas:
                continue
            await process_kaanda(
                kaanda_num,
                DATA_DIR / jname,
                kkey,
                GP_DIR / gname,
                ash_by_k.get(kkey, []),
                csv_by_k.get(kkey, []),
                client,
                sem,
                openrouter_state,
            )


if __name__ == "__main__":
    asyncio.run(main())
