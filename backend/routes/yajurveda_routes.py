from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.library_loader import SingleFileBook
from services.yajurveda_translator import (
    get_chapter_translations_map,
    translate_yajurveda_batch,
)

YAJURVEDA_DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita Yajurveda"
)

YAJURVEDA_KANVA_FILE = "vajasneyi_kanva_samhita_chapters.json"
YAJURVEDA_MADHYADINA_FILE = "vajasneyi_madhyadina_samhita.json"


_PUA_RE = re.compile(r"[\uE000-\uF8FF]")


def _sanitize_text(text: str) -> str:
    return _PUA_RE.sub("", (text or "").replace("\ue001", "ं"))


def _normalize_yajurveda_rows(rows: List[Any]) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        chapter_value = row.get("chapter") if row.get("chapter") is not None else row.get("adhyaya")
        if not isinstance(chapter_value, int):
            continue
        normalized.append(
            {
                "chapter": chapter_value,
                "verse": 1,
                "text": _sanitize_text(row.get("text") or ""),
                "type": str(row.get("samhita") or ""),
                "samhita": row.get("samhita") or "",
                "translations": row.get("translations") if isinstance(row.get("translations"), dict) else {},
            }
        )
    return normalized


def _filter_yajurveda_chapter(rows: list, chapter_number: int) -> list:
    results: list = []
    for row in rows:
        if row.get("chapter") == chapter_number:
            results.append({**row, "verse": len(results) + 1})
    return results


def _group_yajurveda_chapters(rows: list) -> Dict[int, list]:
    chapters: Dict[int, list] = {}
    for row in rows:
        ch = row.get("chapter")
        if isinstance(ch, int):
            chapters.setdefault(ch, []).append(row)
    for ch in chapters:
        for idx, v in enumerate(chapters[ch]):
            v["verse"] = idx + 1
    return chapters


_loader = SingleFileBook(
    book="yajurveda",
    book_title="Yajurveda",
    chapter_label="Chapter",
    data_files=[
        YAJURVEDA_DATA_DIR / YAJURVEDA_KANVA_FILE,
        YAJURVEDA_DATA_DIR / YAJURVEDA_MADHYADINA_FILE,
    ],
    normalize_rows=_normalize_yajurveda_rows,
    filter_chapter=_filter_yajurveda_chapter,
    group_chapters=_group_yajurveda_chapters,
)

router = APIRouter(prefix="/library/yajurveda", tags=["Yajurveda"])


class TranslationRequestItem(BaseModel):
    index: int = Field(..., ge=0)
    text: Optional[str] = None


class BatchTranslationRequest(BaseModel):
    chapter: int = Field(..., ge=1, le=40)
    items: List[TranslationRequestItem] = Field(..., min_length=1, max_length=30)


@router.get("/chapter/{chapter_number}")
async def get_yajurveda_chapter(chapter_number: int):
    verses = await _loader.get_chapter(chapter_number)
    needs_db_merge = any(
        not (isinstance(v.get("translations"), dict) and v["translations"].get("hindi") and v["translations"].get("english"))
        for v in verses
    )
    if needs_db_merge:
        cached_map = await get_chapter_translations_map(chapter_number)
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
        "book": "yajurveda",
        "chapter": chapter_number,
        "total_verses": len(verses),
        "verses": verses,
    }


@router.get("/all")
async def get_all_yajurveda_chapters():
    return await _loader.get_all()


@router.post("/translations")
async def translate_yajurveda_verses(req: BatchTranslationRequest):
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

    translations = await translate_yajurveda_batch(req.chapter, items_with_text)
    return {
        "chapter": req.chapter,
        "translations": {str(idx): val for idx, val in translations.items()},
    }
