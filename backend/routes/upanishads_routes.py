from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.library_loader import SingleFileBook
from services.upanishads_translator import (
    get_upanishad_translations_map,
    translate_upanishads_batch,
)

UPANISHADS_DATA_FILE = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "upanishads_data.json"
)

_loader = SingleFileBook(
    book="upanishads",
    book_title="Upanishads",
    chapter_label="Chapter",
    data_files=[UPANISHADS_DATA_FILE],
)

router = APIRouter(prefix="/library/upanishads", tags=["Upanishads"])


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class BatchTranslationRequest(BaseModel):
    chapter: int = Field(..., ge=1, le=20)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.get("/chapter/{chapter_number}")
async def get_upanishads_chapter(chapter_number: int):
    verses = await _loader.get_chapter(chapter_number)
    needs_db_merge = any(
        not (isinstance(v.get("translations"), dict) and v["translations"].get("hindi") and v["translations"].get("english"))
        for v in verses
    )
    if needs_db_merge:
        cached_map = await get_upanishad_translations_map(chapter_number)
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
        "book": "upanishads",
        "chapter": chapter_number,
        "total_verses": len(verses),
        "verses": verses,
    }


@router.get("/all")
async def get_all_upanishads_chapters():
    return await _loader.get_all()


@router.post("/translations")
async def translate_upanishads_verses(req: BatchTranslationRequest):
    chapter_verses: Optional[List[Dict[str, Any]]] = None
    items_with_text: List[tuple[int, str]] = []

    for item in req.items:
        text = (item.text or "").strip()
        if not text:
            if chapter_verses is None:
                chapter_verses = await _loader.get_chapter(req.chapter)
            if 0 <= item.index < len(chapter_verses):
                text = (chapter_verses[item.index].get("text") or "").strip()
        if text:
            items_with_text.append((item.index, text))

    translations = await translate_upanishads_batch(req.chapter, items_with_text)
    return {
        "chapter": req.chapter,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
