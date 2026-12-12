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

TRANSLATIONS_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "classic_books_translations.db"
BATCH_SIZE = 15

BOOK_DISPLAY_NAMES = {
    "garuda-purana": "Garuda Purana (Saroddhara)",
    "devi-bhagavatam": "Sri Devi Bhagavatam",
    "advaita-bodha-deepika": "Advaita Bodha Deepika",
    "science-of-breath": "Science of Breath",
    "devi-mahatmyam": "Devi Mahatmyam (Durga Saptashati)",
}

_db_init_lock = asyncio.Lock()
_db_initialized = False
_in_flight: Dict[Tuple[str, int, int], asyncio.Future] = {}


def _hash_text(text: str) -> str:
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


def _init_db_sync() -> None:
    TRANSLATIONS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS translations (
                book_id TEXT NOT NULL,
                chapter_number INTEGER NOT NULL,
                section_index INTEGER NOT NULL,
                text_hash TEXT NOT NULL,
                hindi TEXT NOT NULL,
                sanskrit TEXT NOT NULL DEFAULT '',
                updated_at INTEGER NOT NULL,
                PRIMARY KEY (book_id, chapter_number, section_index)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_classic_text_hash ON translations(text_hash)"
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


def _get_chapter_map_sync(book_id: str, chapter_number: int) -> Dict[int, Dict[str, str]]:
    if not TRANSLATIONS_DB_PATH.exists():
        return {}
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        rows = conn.execute(
            "SELECT section_index, hindi, sanskrit FROM translations WHERE book_id = ? AND chapter_number = ?",
            (book_id, chapter_number),
        ).fetchall()
    return {
        int(idx): {"hindi": hindi or "", "sanskrit": sanskrit or ""}
        for idx, hindi, sanskrit in rows
        if _is_valid_hindi(hindi or "") or sanskrit
    }


async def get_classic_chapter_translations_map(
    book_id: str,
    chapter_number: int,
) -> Dict[int, Dict[str, str]]:
    """Return cached Hindi (and optional Sanskrit) entries keyed by 0-based section index."""
    await _ensure_db()
    return await asyncio.to_thread(_get_chapter_map_sync, book_id, chapter_number)


def _lookup_cached_items_sync(
    book_id: str,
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
            SELECT section_index, text_hash, hindi, sanskrit
            FROM translations
            WHERE book_id = ? AND chapter_number = ? AND section_index IN ({placeholders})
            """,
            [book_id, chapter_number, *indices],
        ).fetchall()

        by_index: Dict[int, Tuple[str, str, str]] = {
            int(r[0]): (r[1], r[2], r[3]) for r in rows
        }
        missing_hashes: List[Tuple[int, str]] = []
        for idx, text in items:
            t_hash = _hash_text(text) if text else ""
            cached = by_index.get(idx)
            if cached and (not t_hash or cached[0] == t_hash) and _is_valid_hindi(cached[1] or ""):
                result[idx] = {"hindi": cached[1], "sanskrit": cached[2] or ""}
                continue
            if t_hash:
                missing_hashes.append((idx, t_hash))

        if missing_hashes:
            hashes = list({h for _, h in missing_hashes})
            h_placeholders = ",".join("?" for _ in hashes)
            hash_rows = conn.execute(
                f"""
                SELECT text_hash, hindi, sanskrit
                FROM translations
                WHERE text_hash IN ({h_placeholders})
                """,
                hashes,
            ).fetchall()
            by_hash = {r[0]: (r[1], r[2]) for r in hash_rows if r[1]}
            for idx, t_hash in missing_hashes:
                if t_hash in by_hash:
                    hi, sa = by_hash[t_hash]
                    result[idx] = {"hindi": hi, "sanskrit": sa or ""}

    return result


def _save_translations_sync(
    book_id: str,
    chapter_number: int,
    entries: List[Tuple[int, str, str, str]],
) -> None:
    if not entries:
        return
    now = int(time.time())
    with sqlite3.connect(str(TRANSLATIONS_DB_PATH), timeout=15.0) as conn:
        conn.executemany(
            """
            INSERT INTO translations (book_id, chapter_number, section_index, text_hash, hindi, sanskrit, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(book_id, chapter_number, section_index) DO UPDATE SET
                text_hash = excluded.text_hash,
                hindi = excluded.hindi,
                sanskrit = CASE WHEN excluded.sanskrit != '' THEN excluded.sanskrit ELSE translations.sanskrit END,
                updated_at = excluded.updated_at
            """,
            [(book_id, chapter_number, idx, t_hash, hi, sa, now) for idx, t_hash, hi, sa in entries],
        )
        conn.commit()


def _is_valid_hindi(text: str) -> bool:
    s = (text or "").strip()
    if not s or not re.search(r"[\u0900-\u097F]", s):
        return False
    dev_count = len(re.findall(r"[\u0900-\u097F]", s))
    latin_count = len(re.findall(r"[A-Za-z]", s))
    return dev_count > 0 and dev_count >= latin_count


def _clean_english_for_mt(text: str) -> str:
    s = (text or "").strip()
    s = re.sub(r"\bs\s+o\b", "so", s)
    s = re.sub(r"\binto\s+xicated\b", "intoxicated", s)
    s = re.sub(r"\baccr\s+ues\b", "accrues", s)
    s = re.sub(r"\s+([,;:.!?])", r"\1", s)
    s = s.replace(",.", ",")
    repl = str.maketrans({
        "ā": "a", "â": "a", "Ā": "A", "Â": "A",
        "ī": "i", "î": "i", "Ī": "I", "Î": "I",
        "ū": "u", "û": "u", "Ū": "U", "Û": "U",
        "ṛ": "ri", "Ṛ": "Ri", "ḷ": "lri",
        "ē": "e", "ê": "e", "ō": "o", "ô": "o",
        "ś": "sh", "Ś": "Sh", "ṣ": "sh", "Ṣ": "Sh",
        "ṇ": "n", "Ṇ": "N", "ṅ": "n", "ñ": "n",
        "ṭ": "t", "Ṭ": "T", "ḍ": "d", "Ḍ": "D",
        "ḥ": "h", "ṁ": "m", "ṃ": "m",
    })
    s = s.translate(repl)
    s = re.sub(r"\bSuta said:", "Suta Ji said:", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _split_text_for_mt(text: str, max_chars: int = 1200) -> List[str]:
    clean = (text or "").strip()
    if not clean or len(clean) <= max_chars:
        return [clean] if clean else []

    parts = [p.strip() for p in re.split(r"\n+|(?<=[.!?])\s+", clean) if p.strip()]
    out: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for part in parts:
        if len(part) > max_chars:
            if cur:
                out.append(" ".join(cur))
                cur = []
                cur_len = 0
            words = part.split()
            wcur: List[str] = []
            wlen = 0
            for w in words:
                if wcur and wlen + len(w) + 1 > max_chars:
                    out.append(" ".join(wcur))
                    wcur = [w]
                    wlen = len(w)
                else:
                    wcur.append(w)
                    wlen += len(w) + 1
            if wcur:
                out.append(" ".join(wcur))
        elif cur and cur_len + len(part) + 1 > max_chars:
            out.append(" ".join(cur))
            cur = [part]
            cur_len = len(part)
        else:
            cur.append(part)
            cur_len += len(part) + 1
    if cur:
        out.append(" ".join(cur))
    return out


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
        if not _is_valid_hindi(hindi):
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
            parsed[target_idx] = {"hindi": hindi, "sanskrit": ""}

    return parsed


def _build_translation_prompt(book_id: str, chapter_number: int, chunk: List[Tuple[int, str]]) -> str:
    book_name = BOOK_DISPLAY_NAMES.get(book_id, book_id)
    payload = [{"id": pos, "english": text} for pos, (_, text) in enumerate(chunk)]
    return (
        f"You are a Sanskrit and Hindi Purana scholar translating passages from {book_name} (Chapter {chapter_number}).\n"
        "For each English passage below, provide:\n"
        "`hindi`: A complete, faithful, respectful, and clear Hindi translation in pure modern Devanagari.\n"
        "Rules:\n"
        "- Translate the ENTIRE passage completely; never skip or summarize sentences.\n"
        "- Clean up minor OCR spacing glitches in the English input naturally while preserving exact meaning.\n"
        "- Preserve proper nouns and sacred terms accurately in Devanagari (e.g., विष्णु, गरुड़, यम, मधुसूदन, नैमिषारण्य, शौनक, सूतजी, तार्क्ष्य, वैतरणी, पितृ, मोक्ष).\n"
        "- NEVER include asterisks `*`, markdown formatting, footnote digits, or Latin/English letters inside `hindi`.\n"
        "- Return one entry for EVERY `id` in the input, preserving the exact `id`.\n"
        "- Return ONLY valid JSON in the exact schema:\n"
        '{"translations":[{"id":0,"hindi":"..."}]}\n\n'
        f"Input:\n{json.dumps(payload, ensure_ascii=False)}"
    )


async def _call_openrouter(prompt: str, chunk: List[Tuple[int, str]], model: str) -> Dict[int, Dict[str, str]]:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=60.0) as client:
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


async def _call_groq(prompt: str, chunk: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")

    last_err = "unknown"
    async with httpx.AsyncClient(timeout=60.0) as client:
        for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
            payload: Dict[str, Any] = {
                "model": model,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.15,
            }
            if model.startswith("openai/gpt-oss"):
                payload["reasoning_effort"] = "low"
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code == 200:
                body = resp.json()
                content = body["choices"][0]["message"]["content"]
                return _parse_json_payload(content, chunk)
            last_err = f"Groq {model} HTTP {resp.status_code}: {resp.text[:200]}"

    raise RuntimeError(last_err)


async def _call_nvidia(prompt: str, chunk: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    raw_key = os.environ.get("NVIDIA_API_KEY", "")
    api_key = "".join(ch for ch in raw_key if ch.isascii()).strip()
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY is not configured")

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "google/gemma-3-12b-it",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.15,
                "max_tokens": 4096,
            },
        )
    if resp.status_code != 200:
        raise RuntimeError(f"NVIDIA HTTP {resp.status_code}: {resp.text[:200]}")

    body = resp.json()
    content = body["choices"][0]["message"]["content"]
    return _parse_json_payload(content, chunk)


async def _translate_single_google(client: httpx.AsyncClient, text: str) -> str:
    cleaned = _clean_english_for_mt(text)
    if not cleaned:
        return ""
    parts = _split_text_for_mt(cleaned, max_chars=1200)
    translated_parts: List[str] = []
    for part in parts:
        resp = await client.post(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "en", "tl": "hi", "dt": "t"},
            data={"q": part},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Google Translate HTTP {resp.status_code}")
        payload = resp.json()
        segs = payload[0] if isinstance(payload, list) and payload else []
        joined = "".join(seg[0] for seg in segs if isinstance(seg, list) and seg and seg[0])
        if joined.strip():
            translated_parts.append(joined.strip())
    hindi = "\n\n".join(translated_parts).strip()
    hindi = re.sub(r"सुता ने कहा\s*:", "सूत जी ने कहा:", hindi)
    return hindi if _is_valid_hindi(hindi) else ""


async def _call_google_translate(chunk: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    parsed: Dict[int, Dict[str, str]] = {}
    sem = asyncio.Semaphore(5)

    async def _run_item(client: httpx.AsyncClient, idx: int, text: str) -> None:
        async with sem:
            hi = await _translate_single_google(client, text)
            if hi:
                parsed[idx] = {"hindi": hi, "sanskrit": ""}

    async with httpx.AsyncClient(timeout=25.0) as client:
        await asyncio.gather(*(_run_item(client, idx, text) for idx, text in chunk), return_exceptions=True)

    if not parsed:
        raise RuntimeError("Google Translate returned no valid Hindi translations")
    return parsed


async def _translate_chunk(
    book_id: str,
    chapter_number: int,
    chunk: List[Tuple[int, str]],
) -> Dict[int, Dict[str, str]]:
    prompt = _build_translation_prompt(book_id, chapter_number, chunk)
    errors: List[str] = []

    try:
        result = await _call_groq(prompt, chunk)
        if result:
            return result
    except Exception as exc:
        errors.append(f"groq: {exc}")

    try:
        result = await _call_nvidia(prompt, chunk)
        if result:
            return result
    except Exception as exc:
        errors.append(f"nvidia: {exc}")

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

    try:
        result = await _call_google_translate(chunk)
        if result:
            return result
    except Exception as exc:
        errors.append(f"google-translate: {exc}")

    raise RuntimeError("All classic book translation providers failed: " + " | ".join(errors))


async def translate_classic_book_batch(
    book_id: str,
    chapter_number: int,
    items: List[Tuple[int, str]],
) -> Dict[int, Dict[str, str]]:
    """Return Hindi translations for requested sections, translating and caching misses."""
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

    results = await asyncio.to_thread(_lookup_cached_items_sync, book_id, chapter_number, deduped)
    missing = [(idx, text) for idx, text in deduped if idx not in results]
    if not missing:
        return results

    wait_futures: Dict[int, asyncio.Future] = {}
    to_translate: List[Tuple[int, str]] = []
    loop = asyncio.get_running_loop()

    for idx, text in missing:
        key = (book_id, chapter_number, idx)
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
                translated = await _translate_chunk(book_id, chapter_number, chunk)
                entries_to_save: List[Tuple[int, str, str, str]] = []

                for idx, text in chunk:
                    key = (book_id, chapter_number, idx)
                    entry = translated.get(idx)
                    if entry and entry.get("hindi"):
                        entries_to_save.append(
                            (idx, _hash_text(text), entry["hindi"], entry.get("sanskrit", ""))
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
                    await asyncio.to_thread(_save_translations_sync, book_id, chapter_number, entries_to_save)
        except Exception as exc:
            logger.warning("Classic book batch translation error (%s ch %s): %s", book_id, chapter_number, exc)
            for idx, _ in to_translate:
                fut = _in_flight.pop((book_id, chapter_number, idx), None)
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
