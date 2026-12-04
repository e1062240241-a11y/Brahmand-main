from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.library_loader import ChapterFileBook
from services.rigveda_translator import (
    get_mandala_translations_map,
    translate_rigveda_batch,
)

RIGVEDA_DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Rigveda"
)


def _normalize_rigveda_mandala(rows: List[Any], mandala_number: int) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        verse_number = row.get("sukta")
        if not isinstance(verse_number, int):
            verse_number = len(normalized) + 1
        normalized.append(
            {
                "chapter": mandala_number,
                "verse": verse_number,
                "text": row.get("text") or "",
                "type": "",
                "mandala": row.get("mandala") or mandala_number,
                "sukta": row.get("sukta") or verse_number,
                "translations": row.get("translations") if isinstance(row.get("translations"), dict) else {},
            }
        )
    return normalized


_loader = ChapterFileBook(
    book="rigveda",
    book_title="Rigveda",
    chapter_label="Mandala",
    data_dir=RIGVEDA_DATA_DIR,
    chapter_count=10,
    chapter_file=lambda n: RIGVEDA_DATA_DIR / f"rigveda_mandala_{n}.json",
    normalize=_normalize_rigveda_mandala,
)

router = APIRouter(prefix="/library/rigveda", tags=["Rigveda"])


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class BatchTranslationRequest(BaseModel):
    mandala: int = Field(..., ge=1, le=10)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.get("/chapter/{chapter_number}")
async def get_rigveda_chapter(chapter_number: int):
    verses = await _loader.get_chapter(chapter_number)
    needs_db_merge = any(
        not (isinstance(v.get("translations"), dict) and v["translations"].get("hindi") and v["translations"].get("english"))
        for v in verses
    )
    if needs_db_merge:
        cached_map = await get_mandala_translations_map(chapter_number)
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
        "book": "rigveda",
        "chapter": chapter_number,
        "total_verses": len(verses),
        "verses": verses,
    }


@router.get("/all")
async def get_all_rigveda_chapters():
    return await _loader.get_all()


@router.post("/translations")
async def translate_rigveda_verses(req: BatchTranslationRequest):
    chapter_verses: Optional[List[Dict[str, Any]]] = None
    items_with_text: List[tuple[int, str]] = []

    for item in req.items:
        text = (item.text or "").strip()
        if not text:
            if chapter_verses is None:
                chapter_verses = await _loader.get_chapter(req.mandala)
            if 0 <= item.index < len(chapter_verses):
                text = (chapter_verses[item.index].get("text") or "").strip()
        if text:
            items_with_text.append((item.index, text))

    translations = await translate_rigveda_batch(req.mandala, items_with_text)
    return {
        "mandala": req.mandala,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
