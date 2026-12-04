from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.library_loader import ChapterFileBook
from services.ramayan_translator import (
    get_kaanda_translations_map,
    translate_ramayan_batch,
)

RAMAYAN_DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita ValmikiRamayana"
)

RAMAYAN_KAANDA_FILES: Dict[int, str] = {
    1: "1_balakanda.json",
    2: "2_ayodhyakanda.json",
    3: "3_aranyakanda.json",
    4: "4_kishkindhakanda.json",
    5: "5_sundarakanda.json",
    6: "6_yudhhakanda.json",
    7: "7_uttarakanda.json",
}


def _normalize_ramayan_kaanda(rows: List[Any], kaanda_number: int) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        verse_number = row.get("shloka")
        if not isinstance(verse_number, int):
            verse_number = len(normalized) + 1
        normalized.append(
            {
                "chapter": kaanda_number,
                "verse": verse_number,
                "text": row.get("text") or "",
                "type": "",
                "kaand": row.get("kaanda") or "",
                "sarg": row.get("sarg"),
                "translations": row.get("translations") if isinstance(row.get("translations"), dict) else {},
            }
        )
    return normalized


_loader = ChapterFileBook(
    book="ramayan",
    book_title="Ramayan",
    chapter_label="Kaanda",
    data_dir=RAMAYAN_DATA_DIR,
    chapter_count=7,
    chapter_file=lambda n: RAMAYAN_DATA_DIR / RAMAYAN_KAANDA_FILES[n],
    normalize=_normalize_ramayan_kaanda,
)

router = APIRouter(prefix="/library/ramayan", tags=["Ramayan"])


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class BatchTranslationRequest(BaseModel):
    kaanda: int = Field(..., ge=1, le=7)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.get("/chapter/{chapter_number}")
async def get_ramayan_chapter(chapter_number: int):
    verses = await _loader.get_chapter(chapter_number)
    needs_db_merge = any(
        not (isinstance(v.get("translations"), dict) and v["translations"].get("hindi") and v["translations"].get("english"))
        for v in verses
    )
    if needs_db_merge:
        cached_map = await get_kaanda_translations_map(chapter_number)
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
        "book": "ramayan",
        "chapter": chapter_number,
        "total_verses": len(verses),
        "verses": verses,
    }


@router.get("/all")
async def get_all_ramayan_chapters():
    return await _loader.get_all()


@router.post("/translations")
async def translate_ramayan_verses(req: BatchTranslationRequest):
    chapter_verses: Optional[List[Dict[str, Any]]] = None
    items_with_text: List[tuple[int, str]] = []

    for item in req.items:
        text = (item.text or "").strip()
        if not text:
            if chapter_verses is None:
                chapter_verses = await _loader.get_chapter(req.kaanda)
            if 0 <= item.index < len(chapter_verses):
                text = (chapter_verses[item.index].get("text") or "").strip()
        if text:
            items_with_text.append((item.index, text))

    translations = await translate_ramayan_batch(req.kaanda, items_with_text)
    return {
        "kaanda": req.kaanda,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
