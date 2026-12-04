from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.library_loader import ChapterFileBook
from services.ramcharitmanas_translator import (
    get_kand_translations_map,
    translate_ramcharitmanas_batch,
)

RAMCHARITMANAS_DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Ramcharitmanas"
)

KAND_FILE_PREFIXES: Dict[int, str] = {
    1: "1_बाल_काण्ड_data",
    2: "2_अयोध्या_काण्ड_data",
    3: "3_अरण्य_काण्ड_data",
    4: "4_किष्किन्धा_काण्ड_data",
    5: "5_सुंदर_काण्ड_data",
    6: "6_लंका_काण्ड_data",
    7: "7_उत्तर_काण्ड_data",
}


def _normalize_ramcharitmanas_kand(rows: List[Any], kand_number: int) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        normalized.append(
            {
                "chapter": kand_number,
                "verse": i + 1,
                "text": row.get("content") or "",
                "type": row.get("type") or "",
                "kaand": row.get("kaand") or "",
                "translations": row.get("translations") if isinstance(row.get("translations"), dict) else {},
            }
        )
    return normalized


_loader = ChapterFileBook(
    book="ramcharitmanas",
    book_title="Ramcharitmanas",
    chapter_label="Kand",
    data_dir=RAMCHARITMANAS_DATA_DIR,
    chapter_count=7,
    chapter_file=lambda n: RAMCHARITMANAS_DATA_DIR / f"{KAND_FILE_PREFIXES[n]}.json",
    normalize=_normalize_ramcharitmanas_kand,
)

router = APIRouter(prefix="/library/ramcharitmanas", tags=["Ramcharitmanas"])


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class BatchTranslationRequest(BaseModel):
    kand: int = Field(..., ge=1, le=7)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.get("/chapter/{chapter_number}")
async def get_ramcharitmanas_chapter(chapter_number: int):
    verses = await _loader.get_chapter(chapter_number)
    needs_db_merge = any(
        not (isinstance(v.get("translations"), dict) and v["translations"].get("hindi") and v["translations"].get("english"))
        for v in verses
    )
    if needs_db_merge:
        cached_map = await get_kand_translations_map(chapter_number)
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
        "book": "ramcharitmanas",
        "chapter": chapter_number,
        "total_verses": len(verses),
        "verses": verses,
    }


@router.get("/all")
async def get_all_ramcharitmanas_chapters():
    return await _loader.get_all()


@router.post("/translations")
async def translate_ramcharitmanas_verses(req: BatchTranslationRequest):
    chapter_verses: Optional[List[Dict[str, Any]]] = None
    items_with_text: List[tuple[int, str]] = []

    for item in req.items:
        text = (item.text or "").strip()
        if not text:
            if chapter_verses is None:
                chapter_verses = await _loader.get_chapter(req.kand)
            if 0 <= item.index < len(chapter_verses):
                text = (chapter_verses[item.index].get("text") or "").strip()
        if text:
            items_with_text.append((item.index, text))

    translations = await translate_ramcharitmanas_batch(req.kand, items_with_text)
    return {
        "kand": req.kand,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
