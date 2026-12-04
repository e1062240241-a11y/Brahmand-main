from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.library_loader import ChapterFileBook
from services.mahabharata_translator import (
    get_book_translations_map,
    translate_mahabharata_batch,
)

MAHABHARATA_DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Mahabharata"
)


def _normalize_mahabharata_book(rows: List[Any], book_number: int) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        verse_number = row.get("shloka")
        if not isinstance(verse_number, int):
            verse_number = len(normalized) + 1
        normalized.append(
            {
                "chapter": book_number,
                "verse": verse_number,
                "text": row.get("text") or "",
                "type": "",
                "book": row.get("book"),
                "chapter_number": row.get("chapter"),
                "translations": row.get("translations") if isinstance(row.get("translations"), dict) else {},
            }
        )
    return normalized


_loader = ChapterFileBook(
    book="mahabharata",
    book_title="Mahabharata",
    chapter_label="Book",
    data_dir=MAHABHARATA_DATA_DIR,
    chapter_count=18,
    chapter_file=lambda n: MAHABHARATA_DATA_DIR / f"mahabharata_book_{n}.json",
    normalize=_normalize_mahabharata_book,
)

router = APIRouter(prefix="/library/mahabharata", tags=["Mahabharata"])


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class BatchTranslationRequest(BaseModel):
    book: int = Field(..., ge=1, le=18)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.get("/book/{chapter_number}")
async def get_mahabharata_book(chapter_number: int):
    verses = await _loader.get_chapter(chapter_number)
    needs_db_merge = any(
        not (isinstance(v.get("translations"), dict) and v["translations"].get("hindi") and v["translations"].get("english"))
        for v in verses
    )
    if needs_db_merge:
        cached_map = await get_book_translations_map(chapter_number)
        if cached_map:
            enriched: List[Dict[str, Any]] = []
            for idx, verse in enumerate(verses):
                existing = verse.get("translations") if isinstance(verse.get("translations"), dict) else {}
                if existing.get("hindi") and existing.get("english"):
                    enriched.append(verse)
                    continue
                trans = cached_map.get(idx)
                if trans:
                    enriched.append({**verse, "translations": trans})
                else:
                    enriched.append(verse)
            verses = enriched

    return {
        "book": "mahabharata",
        "chapter": chapter_number,
        "total_verses": len(verses),
        "verses": verses,
    }


@router.get("/all")
async def get_all_mahabharata_books():
    return await _loader.get_all()


@router.post("/translations")
async def translate_mahabharata_verses(req: BatchTranslationRequest):
    chapter_verses: Optional[List[Dict[str, Any]]] = None
    items_with_text: List[tuple[int, str]] = []

    for item in req.items:
        text = (item.text or "").strip()
        if not text:
            if chapter_verses is None:
                chapter_verses = await _loader.get_chapter(req.book)
            if 0 <= item.index < len(chapter_verses):
                text = (chapter_verses[item.index].get("text") or "").strip()
        if text:
            items_with_text.append((item.index, text))

    translations = await translate_mahabharata_batch(req.book, items_with_text)
    return {
        "book": req.book,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
