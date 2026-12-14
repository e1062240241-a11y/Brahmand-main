"""
Unified API routes for Brahmand Library's Classic Sacred Texts
(Garuda Purana, Sri Devi Bhagavatam, Advaita Bodha Deepika, Science of Breath).

Routes mounted under `/api/library/books`:
  - GET /library/books
  - GET /library/books/{book_id}/chapters
  - GET /library/books/{book_id}/chapter/{chapter_number}
  - POST /library/books/{book_id}/translations
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.classic_books_translator import (
    get_classic_chapter_translations_map,
    translate_classic_book_batch,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "classic_books"

ALLOWED_BOOK_IDS = (
    "garuda-purana",
    "devi-bhagavatam",
    "advaita-bodha-deepika",
    "science-of-breath",
    "devi-mahatmyam",
    "shrimad-bhagavat-mahapuran",
    "shiva-purana",
)

router = APIRouter(prefix="/library/books", tags=["Classic Books"])

_cache_lock = threading.Lock()
_book_cache: Dict[str, Dict[str, Any]] = {}


def _load_book(book_id: str) -> Dict[str, Any]:
    if book_id not in ALLOWED_BOOK_IDS:
        raise HTTPException(status_code=404, detail=f"Book '{book_id}' not found")

    with _cache_lock:
        if book_id in _book_cache:
            return _book_cache[book_id]

    json_path = DATA_DIR / f"{book_id}.json"
    if not json_path.exists():
        raise HTTPException(status_code=404, detail=f"Data for book '{book_id}' not found")

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to load book '{book_id}': {exc}") from exc

    with _cache_lock:
        _book_cache[book_id] = data
    return data


@router.get("")
def list_classic_books() -> Dict[str, Any]:
    """Return metadata and chapter counts for all classic sacred books."""
    items: List[Dict[str, Any]] = []
    for book_id in ALLOWED_BOOK_IDS:
        data = _load_book(book_id)
        chapters = data.get("chapters", [])
        items.append({
            "id": data["id"],
            "title": data["title"],
            "title_hi": data.get("title_hi", data["title"]),
            "subtitle": data.get("subtitle", ""),
            "author": data.get("author", ""),
            "language": data.get("language", "English"),
            "chapter_label": data.get("chapter_label", "Chapter"),
            "total_chapters": len(chapters),
        })
    return {"books": items}


@router.get("/{book_id}/chapters")
def list_book_chapters(book_id: str) -> Dict[str, Any]:
    """Return chapter index (without full section bodies) for fast navigation."""
    data = _load_book(book_id)
    chapters = [
        {
            "chapter": ch["chapter"],
            "title": ch["title"],
            "subtitle": ch.get("subtitle", ""),
            "section_count": len(ch.get("sections", [])),
        }
        for ch in data.get("chapters", [])
    ]
    return {
        "id": data["id"],
        "title": data["title"],
        "title_hi": data.get("title_hi", data["title"]),
        "subtitle": data.get("subtitle", ""),
        "author": data.get("author", ""),
        "chapter_label": data.get("chapter_label", "Chapter"),
        "total_chapters": len(chapters),
        "chapters": chapters,
    }


@router.get("/{book_id}/chapter/{chapter_number}")
async def get_book_chapter(book_id: str, chapter_number: int) -> Dict[str, Any]:
    """Return full sections for a specific chapter, enriched with cached Hindi/Sanskrit when present."""
    data = _load_book(book_id)
    chapters = data.get("chapters", [])
    for ch in chapters:
        if ch.get("chapter") == chapter_number:
            raw_sections = ch.get("sections", [])
            cached_map = await get_classic_chapter_translations_map(book_id, chapter_number)
            sections: List[Dict[str, Any]] = []
            for idx, sec in enumerate(raw_sections):
                if not isinstance(sec, dict):
                    continue
                cached = cached_map.get(idx) or {}
                hindi = sec.get("hindi") or cached.get("hindi") or ""
                sanskrit = sec.get("sanskrit") or cached.get("sanskrit") or ""
                english = sec.get("text") or ""
                sections.append({
                    **sec,
                    **({"hindi": hindi} if hindi else {}),
                    **({"sanskrit": sanskrit} if sanskrit else {}),
                    "translations": {
                        "hindi": hindi,
                        "english": english,
                    },
                })
            return {
                "book_id": data["id"],
                "book_title": data["title"],
                "book_title_hi": data.get("title_hi", data["title"]),
                "author": data.get("author", ""),
                "chapter_label": data.get("chapter_label", "Chapter"),
                "total_chapters": len(chapters),
                "chapter": ch["chapter"],
                "title": ch["title"],
                "subtitle": ch.get("subtitle", ""),
                "sections": sections,
            }
    raise HTTPException(
        status_code=404,
        detail=f"Chapter {chapter_number} not found in '{book_id}'",
    )


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class ClassicBookTranslationRequest(BaseModel):
    chapter: int = Field(..., ge=1)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.post("/{book_id}/translations")
async def translate_classic_book_sections(book_id: str, req: ClassicBookTranslationRequest) -> Dict[str, Any]:
    """Translate requested classic book sections to Hindi and cache in SQLite."""
    data = _load_book(book_id)
    chapters = data.get("chapters", [])
    target_ch = next((c for c in chapters if c.get("chapter") == req.chapter), None)
    if target_ch is None:
        raise HTTPException(
            status_code=404,
            detail=f"Chapter {req.chapter} not found in '{book_id}'",
        )

    chapter_sections = target_ch.get("sections", [])
    items_with_text: List[tuple[int, str]] = []
    for item in req.items:
        text = (item.text or "").strip()
        if not text and 0 <= item.index < len(chapter_sections):
            text = (chapter_sections[item.index].get("text") or "").strip()
        if text:
            items_with_text.append((item.index, text))

    translations = await translate_classic_book_batch(book_id, req.chapter, items_with_text)
    return {
        "book_id": book_id,
        "chapter": req.chapter,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
