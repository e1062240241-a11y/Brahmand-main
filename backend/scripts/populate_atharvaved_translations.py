#!/usr/bin/env python3
"""
Populate complete Hindi and English translations for all 20 Kaandas (736 Suktas)
of the Atharvaveda Samhita into both SQLite (backend/data/atharvaved_translations.db)
and the per-kaanda JSON files (atharvaveda_kaanda_1..20.json).
"""

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

MT_SITE_PACKAGES = "/Users/Developer/.gemini/antigravity-cli/brain/9a22b62f-7b81-4aff-8730-eb9f17958dbe/scratch/mt_venv/lib/python3.14/site-packages"
if MT_SITE_PACKAGES not in sys.path and Path(MT_SITE_PACKAGES).exists():
    sys.path.insert(0, MT_SITE_PACKAGES)

import translators as ts  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = (
    BACKEND_DIR
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita AtharvaVeda"
)
DB_PATH = BACKEND_DIR / "data" / "atharvaved_translations.db"

CONCURRENCY = 8
MAX_CHUNK_CHARS = 1100
PRIMARY_MODEL = "google/gemini-2.5-flash-lite"
FALLBACK_MODEL = "openai/gpt-4o-mini"

_PUA_RE = re.compile(r"[\uE000-\uF8FF]")
_FOREIGN_IN_HI_RE = re.compile(
    r"[\u0400-\u04FF\u0980-\u09FF\u0A00-\u0D7F\u4E00-\u9FFF\U0001F300-\U0001FAFF\u2600-\u27BF]|[A-Za-z]{2,}"
)
_BAD_IN_EN_RE = re.compile(
    r"[\u0900-\u097F\u0400-\u04FF\u0980-\u09FF\u0A00-\u0D7F\u4E00-\u9FFF\uE000-\uF8FF\U0001F300-\U0001FAFF\u2600-\u27BF]"
)


def sanitize_atharvaved_text(text: str) -> str:
    cleaned = (text or "").replace("\ue003", "ः").replace("\ue28d", "घ्")
    return _PUA_RE.sub("", cleaned)


def hash_sanskrit(text: str) -> str:
    normalized = re.sub(r"\s+", " ", sanitize_atharvaved_text(text).strip())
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
            "CREATE INDEX IF NOT EXISTS idx_atharvaved_text_hash ON translations(text_hash)"
        )
        conn.commit()


def strip_vedic_marks(s: str) -> str:
    return re.sub(r"[\u1CD0-\u1CFF\u0951-\u0954\uA8E0-\uA8FF\u0970\u0971]", "", s or "")


def looks_like_untranslated_sanskrit(hi: str, src: str) -> bool:
    hi_clean = strip_vedic_marks(hi)
    src_clean = strip_vedic_marks(src)
    hi_words = set(re.findall(r"[\u0900-\u097F]{2,}", hi_clean))
    src_words = set(re.findall(r"[\u0900-\u097F]{2,}", src_clean))
    if not hi_words:
        return True
    overlap = len(hi_words & src_words) / max(len(hi_words), 1)
    hindi_markers = {
        "है", "हैं", "हो", "को", "के", "की", "का", "में", "से", "और",
        "हे", "हम", "आप", "तुम", "जो", "यह", "वह", "करते", "करें", "लिए",
    }
    has_marker = bool(hi_words & hindi_markers)
    if overlap > 0.45 and not has_marker:
        return True
    if overlap > 0.65:
        return True
    return False


def is_valid_pair(hi: str, en: str, src: str = "") -> bool:
    hi_s = (hi or "").strip()
    en_s = (en or "").strip()
    if not hi_s or not en_s:
        return False
    if not re.search(r"[\u0900-\u097F]", hi_s):
        return False
    if _PUA_RE.search(hi_s) or _FOREIGN_IN_HI_RE.search(hi_s):
        return False
    if _BAD_IN_EN_RE.search(en_s):
        return False
    if not re.search(r"[A-Za-z]", en_s):
        return False
    if src and looks_like_untranslated_sanskrit(hi_s, src):
        return False
    return True


def clean_hindi(text: str) -> str:
    s = sanitize_atharvaved_text(text).replace("*", "").replace("◊", "").strip()
    s = strip_vedic_marks(s)
    s = _FOREIGN_IN_HI_RE.sub(" ", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def clean_english(text: str) -> str:
    s = sanitize_atharvaved_text(text).replace("*", "").replace("◊", "").strip()
    s = _BAD_IN_EN_RE.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def load_existing_db() -> Dict[Tuple[int, int], Tuple[str, str, str]]:
    if not DB_PATH.exists():
        return {}
    with sqlite3.connect(str(DB_PATH), timeout=30.0) as conn:
        rows = conn.execute(
            "SELECT book_number, verse_index, text_hash, hindi, english FROM translations"
        ).fetchall()
    out: Dict[Tuple[int, int], Tuple[str, str, str]] = {}
    for bnum, vidx, th, hi, en in rows:
        if is_valid_pair(hi, en):
            out[(int(bnum), int(vidx))] = (th, hi.strip(), en.strip())
    return out


def save_entry_to_db(kaanda_number: int, verse_index: int, text_hash: str, hi: str, en: str) -> None:
    now = int(time.time())
    with sqlite3.connect(str(DB_PATH), timeout=30.0) as conn:
        conn.execute(
            """
            INSERT INTO translations (book_number, verse_index, text_hash, hindi, english, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(book_number, verse_index) DO UPDATE SET
                text_hash = excluded.text_hash,
                hindi = excluded.hindi,
                english = excluded.english,
                updated_at = excluded.updated_at
            """,
            (kaanda_number, verse_index, text_hash, hi, en, now),
        )
        conn.commit()


def split_sukta_into_chunks(text: str, max_chars: int = MAX_CHUNK_CHARS) -> List[str]:
    clean = sanitize_atharvaved_text(text).strip()
    if len(clean) <= max_chars:
        return [clean]

    marked = re.sub(r"((?:।।|॥)\s*[\d०-९]+\s*(?:।।|॥))\s*", r"\1\n", clean)
    parts = [p.strip() for p in re.split(r"\n+", marked) if p.strip()]
    if len(parts) <= 1:
        parts = [p.strip() for p in re.split(r"(?<=[।॥])\s+", clean) if p.strip()]
    if len(parts) <= 1:
        return [clean]

    chunks: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for p in parts:
        if len(p) > max_chars:
            if cur:
                chunks.append("\n".join(cur))
                cur = []
                cur_len = 0
            chunks.append(p)
        elif cur and cur_len + len(p) + 1 > max_chars:
            chunks.append("\n".join(cur))
            cur = [p]
            cur_len = len(p)
        else:
            cur.append(p)
            cur_len += len(p) + 1
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def parse_single_json(raw: str, src: str) -> Optional[Tuple[str, str]]:
    cleaned = (raw or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    data = json.loads(cleaned)
    if isinstance(data, list):
        hi_parts = [str(item.get("hindi") or "").strip() for item in data if isinstance(item, dict)]
        en_parts = [str(item.get("english") or "").strip() for item in data if isinstance(item, dict)]
        hi = clean_hindi("\n".join(p for p in hi_parts if p))
        en = clean_english("\n".join(p for p in en_parts if p))
    elif isinstance(data, dict):
        hi = clean_hindi(str(data.get("hindi") or ""))
        en = clean_english(str(data.get("english") or ""))
    else:
        return None

    if is_valid_pair(hi, en, src):
        return (hi, en)
    return None


def _clean_sanskrit_for_mt(text: str) -> str:
    s = strip_vedic_marks(sanitize_atharvaved_text(text))
    s = re.sub(r"([\u0900-\u097F]):", r"\1ः", s)
    s = re.sub(r"(?:।।|॥)\s*[\d०-९]+\s*(?:।।|॥)", ". ", s)
    s = re.sub(r'[“”"◊*]', " ", s)
    s = re.sub(r"[ \t]+", " ", s).strip()
    return s


def _split_for_limit(text: str, max_len: int) -> List[str]:
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= max_len:
        return [text]
    parts = [p.strip() for p in re.split(r"\n+|(?<=[।.!?])\s+", text) if p.strip()]
    out: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for p in parts:
        if len(p) > max_len:
            if cur:
                out.append(" ".join(cur))
                cur = []
                cur_len = 0
            words = p.split()
            wcur: List[str] = []
            wlen = 0
            for w in words:
                if wcur and wlen + len(w) + 1 > max_len:
                    out.append(" ".join(wcur))
                    wcur = [w]
                    wlen = len(w)
                else:
                    wcur.append(w)
                    wlen += len(w) + 1
            if wcur:
                out.append(" ".join(wcur))
        elif cur and cur_len + len(p) + 1 > max_len:
            out.append(" ".join(cur))
            cur = [p]
            cur_len = len(p)
        else:
            cur.append(p)
            cur_len += len(p) + 1
    if cur:
        out.append(" ".join(cur))
    return out


def _mt_translate_chunk_sync(chunk_text: str) -> Tuple[str, str]:
    clean_sa = _clean_sanskrit_for_mt(chunk_text)
    sa_groups = _split_for_limit(clean_sa, 450)

    en_parts: List[str] = []
    hi_parts: List[str] = []
    for g in sa_groups:
        en_raw = ts.translate_text(g, translator="bing", from_language="auto", to_language="en")
        en_c = clean_english(en_raw)
        time.sleep(0.05)
        if en_c:
            en_parts.append(en_c)
            for eg in _split_for_limit(en_c, 800):
                hi_raw = ts.translate_text(
                    eg,
                    translator="bing",
                    from_language="en",
                    to_language="hi",
                )
                hi_c = clean_hindi(hi_raw)
                time.sleep(0.05)
                if hi_c:
                    hi_parts.append(hi_c)
        else:
            hi_raw = ts.translate_text(
                g,
                translator="bing",
                from_language="auto",
                to_language="hi",
            )
            hi_c = clean_hindi(hi_raw)
            time.sleep(0.05)
            if hi_c:
                hi_parts.append(hi_c)
    return ("\n".join(hi_parts), "\n".join(en_parts))


_OPENROUTER_EXHAUSTED = False


async def translate_chunk(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    api_key: str,
    kaanda_number: int,
    sukta_number: int,
    chunk_text: str,
    chunk_idx: int,
    total_chunks: int,
) -> Tuple[str, str]:
    global _OPENROUTER_EXHAUSTED
    part_note = f" (Part {chunk_idx + 1} of {total_chunks})" if total_chunks > 1 else ""
    prompt = (
        f"You are a Vedic Sanskrit scholar translating the Atharvaveda Samhita (Kaanda {kaanda_number}, Sukta {sukta_number}){part_note}.\n"
        "Translate ALL Vedic mantras in the Sanskrit text below into clear modern Hindi prose (खड़ी बोली हिन्दी भावार्थ) AND clear modern English.\n"
        "CRITICAL RULES:\n"
        "- Do NOT copy, repeat, or merely remove accents from the original Sanskrit text in `hindi`! You MUST translate every mantra into natural modern Hindi sentences.\n"
        "- Translate ALL mantras in the excerpt; never skip or summarize.\n"
        "- `hindi`: Pure modern Devanagari Hindi ONLY. ZERO English/Latin letters, ZERO asterisks `*`, ZERO Vedic svara marks, ZERO emojis.\n"
        "- `english`: Clear, faithful modern English translation ONLY. ZERO Devanagari characters, ZERO asterisks `*`, ZERO emojis.\n"
        '- Return ONLY a single valid JSON object: {"hindi": "...", "english": "..."}\n\n'
        f"Sanskrit Text:\n{chunk_text}"
    )

    last_err: Optional[Exception] = None
    if api_key and not _OPENROUTER_EXHAUSTED:
        for attempt in range(4):
            model = PRIMARY_MODEL if attempt < 2 else FALLBACK_MODEL
            try:
                async with sem:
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
                            "max_tokens": 1800,
                        },
                        timeout=60.0,
                    )
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                content = resp.json()["choices"][0]["message"]["content"]
                parsed = parse_single_json(content, chunk_text)
                if parsed:
                    return parsed
                raise RuntimeError(f"Invalid or untranslated Hindi from {model}: {content[:140]}")
            except Exception as exc:
                last_err = exc
                if "402" in str(exc):
                    _OPENROUTER_EXHAUSTED = True
                    break
                await asyncio.sleep(1.0 * (attempt + 1))

    for mt_attempt in range(5):
        try:
            async with sem:
                hi, en = await asyncio.to_thread(_mt_translate_chunk_sync, chunk_text)
            if is_valid_pair(hi, en, chunk_text):
                return (hi, en)
            last_err = RuntimeError("Bing MT failed validation")
        except Exception as mt_exc:
            last_err = mt_exc
        await asyncio.sleep(2.0 * (mt_attempt + 1))

    raise RuntimeError(
        f"Failed Atharvaveda kaanda={kaanda_number} sukta={sukta_number} part {chunk_idx + 1}: {last_err}"
    )


async def translate_entry(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    api_key: str,
    kaanda_number: int,
    sukta_number: int,
    text: str,
) -> Tuple[str, str]:
    chunks = split_sukta_into_chunks(text)
    if len(chunks) == 1:
        return await translate_chunk(
            client, sem, api_key, kaanda_number, sukta_number, chunks[0], 0, 1
        )

    results = await asyncio.gather(
        *[
            translate_chunk(
                client, sem, api_key, kaanda_number, sukta_number, ch, c_idx, len(chunks)
            )
            for c_idx, ch in enumerate(chunks)
        ]
    )
    hi_all = "\n".join(r[0] for r in results if r[0]).strip()
    en_all = "\n".join(r[1] for r in results if r[1]).strip()
    return (hi_all, en_all)


async def main() -> None:
    load_dotenv(BACKEND_DIR / ".env")
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()

    init_db()
    db_cache = load_existing_db()
    sem = asyncio.Semaphore(CONCURRENCY)
    t0 = time.time()

    kaanda_files: List[Tuple[int, Path, List[Dict[str, Any]]]] = []
    total_items = 0
    for k in range(1, 21):
        path = DATA_DIR / f"atharvaveda_kaanda_{k}.json"
        rows: List[Dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
        for row in rows:
            row["text"] = sanitize_atharvaved_text(row.get("text") or "")
        kaanda_files.append((k, path, rows))
        total_items += len(rows)

    async with httpx.AsyncClient(timeout=60.0) as client:
        done_count = 0
        for k, path, rows in kaanda_files:
            pending_indices: List[int] = []
            for v_idx, row in enumerate(rows):
                text = (row.get("text") or "").strip()
                t_hash = hash_sanskrit(text)
                existing_tr = row.get("translations") if isinstance(row.get("translations"), dict) else {}
                if is_valid_pair(existing_tr.get("hindi", ""), existing_tr.get("english", ""), text):
                    hi, en = existing_tr["hindi"].strip(), existing_tr["english"].strip()
                    if (k, v_idx) not in db_cache:
                        save_entry_to_db(k, v_idx, t_hash, hi, en)
                        db_cache[(k, v_idx)] = (t_hash, hi, en)
                    done_count += 1
                    continue
                cached = db_cache.get((k, v_idx))
                if cached and cached[0] == t_hash and is_valid_pair(cached[1], cached[2], text):
                    row["translations"] = {"hindi": cached[1], "english": cached[2]}
                    done_count += 1
                    continue
                pending_indices.append(v_idx)

            async def _worker(v_idx: int) -> None:
                nonlocal done_count
                row = rows[v_idx]
                text = (row.get("text") or "").strip()
                sukta_num = int(row.get("sukta") or (v_idx + 1))
                t_hash = hash_sanskrit(text)
                hi, en = await translate_entry(client, sem, api_key, k, sukta_num, text)
                save_entry_to_db(k, v_idx, t_hash, hi, en)
                row["translations"] = {"hindi": hi, "english": en}
                done_count += 1

            # Process each Kaanda in parallel waves for speed & clean progress logging
            wave_size = 12
            for w_start in range(0, len(pending_indices), wave_size):
                wave = pending_indices[w_start : w_start + wave_size]
                await asyncio.gather(*[_worker(v_idx) for v_idx in wave])
                print(
                    f"[Kaanda {k:2d}/20] {done_count}/{total_items} Suktas done ({time.time() - t0:.1f}s)",
                    flush=True,
                )

            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)

    print(f"All {total_items} Atharvaveda Suktas complete in {time.time() - t0:.1f}s!", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
