#!/usr/bin/env python3
"""
Extract clean, structured chapter & section JSON for Brahmand Library's
classic public-domain sacred books from the cached Hindu-Mythology-Books PDFs.

Outputs to: backend/data/classic_books/<book_id>.json
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from pypdf import PdfReader

PDF_DIR = Path(
    "/Users/Developer/.gemini/antigravity-cli/brain/"
    "d33c1726-50b6-40d7-9ed0-6c51d3c39b03/scratch/hindu_books"
)
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "classic_books"

ROMAN_MAP = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6,
    "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12,
    "XIII": 13, "XIV": 14, "XV": 15, "XVI": 16, "XVII": 17,
    "XVIII": 18, "XIX": 19, "XX": 20,
}

BOOK_WORD_TO_NUM = {
    "FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4,
    "FIFTH": 5, "SIXTH": 6, "SEVENTH": 7, "EIGHTH": 8,
    "NINTH": 9, "TENTH": 10, "ELEVENTH": 11, "TWELFTH": 12,
}


def clean_ocr_line(text: str) -> str:
    """Fix common PDF justification / OCR spacing artifacts without altering words."""
    s = text.replace("\u00a0", " ").replace("\r", "")
    # Collapse spurious space before mid-word Sanskrit diacritics (e.g. Vi ṣṇu -> Viṣṇu)
    s = re.sub(r"(?<=[A-Za-zāīūṛḷēōâîûêô]) +(?=[ṇṣṭḍṅñḥṁ])", "", s)
    # Collapse stretched single-letter runs (3+ single letters separated by spaces)
    def _join_stretched(m: re.Match) -> str:
        return m.group(0).replace(" ", "")
    s = re.sub(r"\b(?:[A-Za-z] ){2,}[A-Za-z]\b", _join_stretched, s)
    # Fix split capital T + lowercase (e.g., "T ruth" -> "Truth", "T o" -> "To")
    s = re.sub(r"\bT (o|he|hat|his|hey|here|hus|ruth|ruly|eacher)\b", r"T\1", s)
    # Fix "M .:" / "D .:"
    s = re.sub(r"\b([MD]) \. ?:", r"\1.:", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def join_wrapped_lines(lines: List[str]) -> str:
    """Join wrapped PDF lines cleanly into readable prose."""
    out: List[str] = []
    for raw in lines:
        line = clean_ocr_line(raw)
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if out and out[-1] not in ("", "--") and out[-1].endswith("-") and not out[-1].endswith("--"):
            # Join hyphenated break across lines
            out[-1] = out[-1][:-1] + line
        elif out and out[-1] != "":
            out[-1] = out[-1] + " " + line
        else:
            out.append(line)
    return "\n\n".join(p for p in out if p.strip()).strip()


def split_numbered_sections(lines: List[str], default_heading: str = "") -> List[Dict[str, str]]:
    """Group lines into numbered sections (`1.`, `1-4.`, etc.) cleanly."""
    sections: List[Dict[str, str]] = []
    cur_num: Optional[str] = None
    cur_lines: List[str] = []
    intro_lines: List[str] = []

    num_pat = re.compile(r"^(\d+(?:-\d+)?)\.\s+(.*)$")

    def flush():
        nonlocal cur_num, cur_lines, intro_lines
        if cur_num is not None:
            txt = join_wrapped_lines(cur_lines)
            if txt:
                sections.append({
                    "number": cur_num,
                    "heading": default_heading if len(sections) == 0 and default_heading else "",
                    "text": txt,
                })
            cur_num = None
            cur_lines = []
        elif intro_lines:
            txt = join_wrapped_lines(intro_lines)
            if txt:
                sections.append({
                    "number": "Intro" if not sections else str(len(sections) + 1),
                    "heading": default_heading if len(sections) == 0 and default_heading else "",
                    "text": txt,
                })
            intro_lines = []

    for raw in lines:
        s = clean_ocr_line(raw)
        m = num_pat.match(s)
        if m:
            flush()
            cur_num = m.group(1)
            cur_lines = [m.group(2)]
        else:
            if cur_num is not None:
                cur_lines.append(raw)
            else:
                intro_lines.append(raw)

    flush()
    return sections


# ---------------------------------------------------------------------------
# 1. GARUDA PURANA (Saroddhara) — 16 Chapters
# ---------------------------------------------------------------------------
def extract_garuda_purana() -> Dict[str, Any]:
    reader = PdfReader(str(PDF_DIR / "garuda_purana.pdf"))
    chapter_defs = [
        (1, 6, "An Account of the Miseries of the Sinful in this World and the Other"),
        (2, 12, "An Account of the Way of Yama"),
        (3, 18, "An Account of the Torments of Yama"),
        (4, 24, "An Account of the Kinds of Sins Which Lead to Hell"),
        (5, 29, "An Account of the Signs of Sins"),
        (6, 34, "An Account of the Miseries of Birth of the Sinful"),
        (7, 38, "An Account of the Story of Babhruvahana"),
        (8, 43, "An Account of the Gifts for the Dying"),
        (9, 52, "An Account of the Rites for the Dying"),
        (10, 56, "An Account of the Gathering of the Bones from the Fire"),
        (11, 64, "An Account of the Offering of the Ten Rice-Balls"),
        (12, 67, "An Account of the Eleventh Day Ceremony"),
        (13, 73, "An Account of the Ceremonies for All Ancestors"),
        (14, 83, "An Account of the City of the King of Justice"),
        (15, 90, "An Account of the Coming to Birth of People Who Have Done Good"),
        (16, 98, "An Account of the Attainment of Liberation"),
    ]
    total_pages = len(reader.pages)
    chapters = []

    # Page 3-5 is Sris Chandra Vasu's Introduction; include as optional Preface inside Ch 1 or start Ch 1..16 cleanly
    for idx, (ch_num, start_page, title) in enumerate(chapter_defs):
        end_page = chapter_defs[idx + 1][1] - 1 if idx + 1 < len(chapter_defs) else total_pages
        raw_lines: List[str] = []
        for pno in range(start_page, end_page + 1):
            page_txt = reader.pages[pno - 1].extract_text() or ""
            for line in page_txt.splitlines():
                stripped = line.strip()
                if not stripped:
                    raw_lines.append("")
                    continue
                if pno == start_page and (
                    stripped == "GARUDA PURANA"
                    or stripped.startswith("HOMAGE TO THE BLESSED")
                    or re.match(r"^CHAPTER\s+[IVXLC]+\.?$", stripped)
                    or stripped.lower().startswith("an account of the ")
                ):
                    continue
                if re.match(r"^(p\.?\s*)?\d+$", stripped):
                    continue
                raw_lines.append(line)

        sections = split_numbered_sections(raw_lines)
        chapters.append({
            "chapter": ch_num,
            "title": title,
            "subtitle": f"Chapter {ch_num} · Garuda Purāna Sāroddhāra",
            "sections": sections,
        })

    return {
        "id": "garuda-purana",
        "title": "Garuda Purana",
        "title_hi": "गरुड़ पुराण (सारोद्धार)",
        "subtitle": "Sāroddhāra · Dialogue of Lord Vishnu & Garuda",
        "author": "Translated by Ernest Wood & S.V. Subrahmanyam (1911)",
        "language": "English",
        "chapter_label": "Chapter",
        "chapters": chapters,
    }


# ---------------------------------------------------------------------------
# 2. SRI DEVI BHAGAVATAM — 12 Books (Skandhas)
# ---------------------------------------------------------------------------
def extract_devi_bhagavatam() -> Dict[str, Any]:
    reader = PdfReader(str(PDF_DIR / "devi_bhagavatam.pdf"))
    book_titles = {
        1: "Book I · Glory of Mahāmāyā & Śuka's Detachment",
        2: "Book II · Dynasties, Vyāsa & King Parīkṣit",
        3: "Book III · Creation, Tri-Śakti & Navarātri Vrata",
        4: "Book IV · Nara-Nārāyaṇa, Prahlāda & Śrī Kṛṣṇa's Birth",
        5: "Book V · Glory of Durgā, Mahiṣāsura & Śumbha-Niśumbha",
        6: "Book VI · Nārada's Pilgrimage, Vṛtrāsura & Maya's Power",
        7: "Book VII · Devī Gītā & Virāṭ-Rūpa Revelation",
        8: "Book VIII · Varāha, Manu's Lineage & Geography of the Worlds",
        9: "Book IX · Prakṛti Khaṇḍa — Sarasvatī, Lakṣmī, Rādhā & Tulasī",
        10: "Book X · Vindhyācala, Svāyambhuva & Sāvarṇi Manus",
        11: "Book XI · Sadācāra, Rudrākṣa, Bhasma & Gāyatrī",
        12: "Book XII · Gāyatrī Kavaca, Sahasranāma & Maṇidvīpa",
    }

    books_lines: Dict[int, List[Tuple[str, List[str]]]] = {b: [] for b in range(1, 13)}
    cur_book = 1
    cur_ch_title = "Chapter I"
    cur_ch_lines: List[str] = []

    def flush_subchapter():
        nonlocal cur_ch_lines
        if cur_ch_lines:
            books_lines[cur_book].append((cur_ch_title, cur_ch_lines))
            cur_ch_lines = []

    book_header_pat = re.compile(r"^THE\s+(\w+)\s+BOOK$", re.I)
    alt_book_pat = re.compile(r"^(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH)\s+BOOK\s*-\s*(Chapter\s+.+)$", re.I)
    ch_pat = re.compile(r"^Chapter\s+([IVXLC]+|\d+)\b(.*)$", re.I)

    for pno in range(6, len(reader.pages) + 1):
        txt = reader.pages[pno - 1].extract_text() or ""
        lines = txt.splitlines()
        i = 0
        while i < len(lines):
            raw = lines[i]
            s = raw.strip()
            i += 1
            if not s:
                cur_ch_lines.append("")
                continue
            if s == "Devi Bhagavatam" or re.match(r"^\d+$", s):
                continue

            bm = book_header_pat.match(s)
            if bm:
                word = bm.group(1).upper()
                if word in BOOK_WORD_TO_NUM and BOOK_WORD_TO_NUM[word] != cur_book:
                    flush_subchapter()
                    cur_book = BOOK_WORD_TO_NUM[word]
                continue

            abm = alt_book_pat.match(s)
            if abm:
                word = abm.group(1).upper()
                new_book = BOOK_WORD_TO_NUM.get(word, cur_book)
                flush_subchapter()
                cur_book = new_book
                title_part = abm.group(2).strip()
                # Look ahead 1 non-empty line for subtitle
                while i < len(lines) and not lines[i].strip():
                    i += 1
                if i < len(lines) and not re.match(r"^\d", lines[i].strip()):
                    sub = clean_ocr_line(lines[i].strip())
                    if len(sub) < 120:
                        title_part = f"{title_part} — {sub}"
                        i += 1
                cur_ch_title = title_part
                continue

            cm = ch_pat.match(s)
            if cm and len(s) < 60:
                flush_subchapter()
                title_part = clean_ocr_line(s)
                while i < len(lines) and not lines[i].strip():
                    i += 1
                if i < len(lines) and not re.match(r"^\d", lines[i].strip()):
                    sub = clean_ocr_line(lines[i].strip())
                    if len(sub) < 120 and not sub.lower().startswith("sûta said"):
                        title_part = f"{title_part} — {sub}"
                        i += 1
                cur_ch_title = title_part
                continue

            cur_ch_lines.append(raw)

    flush_subchapter()

    chapters = []
    for b_num in range(1, 13):
        subchapters = books_lines[b_num]
        sections: List[Dict[str, str]] = []
        for idx, (ch_title, ch_lines) in enumerate(subchapters):
            paras = join_wrapped_lines(ch_lines)
            if not paras:
                continue
            sections.append({
                "number": str(len(sections) + 1),
                "heading": ch_title,
                "text": paras,
            })
        chapters.append({
            "chapter": b_num,
            "title": book_titles[b_num],
            "subtitle": f"Skandha {b_num} · {len(sections)} Chapters",
            "sections": sections,
        })

    return {
        "id": "devi-bhagavatam",
        "title": "Sri Devi Bhagavatam",
        "title_hi": "श्रीमद् देवी भागवत महापुराण",
        "subtitle": "12 Skandhas · Purāṇa of the Divine Mother Śakti",
        "author": "Translated by Swami Vijnanananda (1921)",
        "language": "English",
        "chapter_label": "Skandha",
        "chapters": chapters,
    }


# ---------------------------------------------------------------------------
# 3. ADVAITA BODHA DEEPIKA — Introductory + 8 Chapters
# ---------------------------------------------------------------------------
def extract_advaita_bodha_deepika() -> Dict[str, Any]:
    reader = PdfReader(str(PDF_DIR / "advaita_bodha_deepika.pdf"))
    chapter_defs = [
        (1, 5, 6, "Introductory · Seeking the Lamp of Non-Dual Knowledge", 4),
        (2, 7, 27, "Chapter I · On Superimposition", 2),
        (3, 28, 35, "Chapter II · The Removal of Superimposition", 2),
        (4, 36, 56, "Chapter III · The Means of Accomplishment", 1),
        (5, 57, 72, "Chapter IV · Hearing (Śravaṇa)", 1),
        (6, 73, 84, "Chapter V · Reflection (Manana)", 1),
        (7, 85, 90, "Chapter VI · The Annihilation of Latencies", 1),
        (8, 91, 105, "Chapter VII · Realisation", 1),
        (9, 106, len(reader.pages), "Chapter VIII · The Extinction of the Mind", 1),
    ]

    chapters = []
    for ch_num, start_p, end_p, title, skip_after_hdr in chapter_defs:
        raw_lines: List[str] = []
        for pno in range(start_p, end_p + 1):
            lines = (reader.pages[pno - 1].extract_text() or "").splitlines()
            # Drop top 2 running header lines ("<page>" + "ADVAITA BODHA DEEPIKA")
            idx = 0
            if idx < len(lines) and re.match(r"^\d{1,3}$", lines[idx].strip()):
                idx += 1
            if idx < len(lines) and "ADVAITA BODHA DEEPIKA" in lines[idx].upper():
                idx += 1
            # On chapter opening page, skip the shadow-repeated title lines
            if pno == start_p:
                skipped = 0
                while idx < len(lines) and skipped < skip_after_hdr:
                    s = lines[idx].strip()
                    idx += 1
                    if s:
                        skipped += 1
            for line in lines[idx:]:
                raw_lines.append(line)

        sections = split_numbered_sections(raw_lines)
        chapters.append({
            "chapter": ch_num,
            "title": title,
            "subtitle": f"Part {ch_num} · Non-Dual Vedānta Dialogue",
            "sections": sections,
        })

    return {
        "id": "advaita-bodha-deepika",
        "title": "Advaita Bodha Deepika",
        "title_hi": "अद्वैत बोध दीपिका",
        "subtitle": "Lamp of Non-Dual Knowledge · Master & Disciple",
        "author": "Śrī Karapātra Swāmi · Eng. Translation",
        "language": "English",
        "chapter_label": "Chapter",
        "chapters": chapters,
    }


# ---------------------------------------------------------------------------
# 4. SCIENCE OF BREATH — 16 Chapters
# ---------------------------------------------------------------------------
def extract_science_of_breath() -> Dict[str, Any]:
    reader = PdfReader(str(PDF_DIR / "science_of_breath.pdf"))
    all_lines: List[str] = []
    for pno in range(4, len(reader.pages) + 1):
        txt = reader.pages[pno - 1].extract_text() or ""
        for line in txt.splitlines():
            s = line.strip()
            if pno == 4 and s == "Development.":
                continue
            if re.match(r"^\d{1,3}$", s):
                continue
            if "FB2EPUB" in s or "Эта книга" in s or "Lord KiRon" in s:
                continue
            all_lines.append(line)

    ch_pat = re.compile(r"^CHAPTER\s+([IVXLC]+)\.\s*(.*)$")
    raw_chapters: List[Tuple[int, str, List[str]]] = []
    cur_num = 0
    cur_title = ""
    cur_lines: List[str] = []

    i = 0
    while i < len(all_lines):
        s = all_lines[i].strip()
        m = ch_pat.match(s)
        if m:
            if cur_num > 0:
                raw_chapters.append((cur_num, cur_title, cur_lines))
            cur_num = ROMAN_MAP.get(m.group(1).upper(), len(raw_chapters) + 1)
            cur_title = clean_ocr_line(m.group(2))
            # Some wrapped titles continue onto next uppercase line (e.g. MOUTH- -> BREATHING.)
            while (
                i + 1 < len(all_lines)
                and all_lines[i + 1].strip()
                and all_lines[i + 1].strip().isupper()
                and not all_lines[i + 1].strip().startswith("CHAPTER ")
            ):
                i += 1
                nxt = clean_ocr_line(all_lines[i].strip())
                if cur_title.endswith("-"):
                    cur_title = cur_title[:-1] + nxt
                else:
                    cur_title = f"{cur_title} {nxt}"
            cur_title = cur_title.rstrip(".").title()
            cur_lines = []
        else:
            if cur_num > 0:
                cur_lines.append(all_lines[i])
        i += 1

    if cur_num > 0:
        raw_chapters.append((cur_num, cur_title, cur_lines))

    # Build readable paragraph sections per chapter (group lines where sentence ends cleanly near short line)
    chapters = []
    for ch_num, title, lines in raw_chapters:
        paragraphs: List[str] = []
        buf: List[str] = []
        for raw in lines:
            line = clean_ocr_line(raw)
            if not line:
                continue
            buf.append(line)
            # Heuristic paragraph boundary: line ends sentence and is noticeably shorter than wrap width (~55 chars)
            if len(line) < 46 and line.endswith((".", "!", "?", '"', ".”")):
                paragraphs.append(" ".join(buf))
                buf = []
        if buf:
            paragraphs.append(" ".join(buf))

        # Group every 2-3 paragraphs or exercise blocks cleanly into sections
        sections = [
            {
                "number": str(idx),
                "heading": "",
                "text": para,
            }
            for idx, para in enumerate(paragraphs, start=1)
        ]
        chapters.append({
            "chapter": ch_num,
            "title": title,
            "subtitle": f"Chapter {ch_num} · Yogic Prāṇāyāma",
            "sections": sections,
        })

    return {
        "id": "science-of-breath",
        "title": "Science of Breath",
        "title_hi": "प्राण और श्वास विज्ञान",
        "subtitle": "Complete Manual of Oriental Breathing Philosophy",
        "author": "Yogi Ramacharaka (1903)",
        "language": "English",
        "chapter_label": "Chapter",
        "chapters": chapters,
    }


# ---------------------------------------------------------------------------
# 5. DEVI MAHATMYAM (DURGA SAPTASHATI) — 13 Chapters
# ---------------------------------------------------------------------------
def extract_devi_mahatmyam() -> Dict[str, Any]:
    reader = PdfReader(str(PDF_DIR / "devi_mahatmyam.pdf"))

    chapter_titles_clean = {
        1: "Slaying of Madhu & Kaitabha",
        2: "Slaying of Mahishasura's Armies",
        3: "Slaying of Mahishasura",
        4: "Sakradi Stuti (Prayer of the Gods)",
        5: "Devi & the Emissary Dialogue",
        6: "Slaying of Dhumralochana",
        7: "Slaying of Chanda & Munda",
        8: "Slaying of Raktabija",
        9: "Slaying of Nishumbha",
        10: "Slaying of Shumbha",
        11: "Narayani Stuti (Hymn to Narayani)",
        12: "Phalashruti · Glory of Devi Mahatmyam",
        13: "Boons to King Suratha & Vaisya Samadhi",
    }
    charita_labels = {
        1: "Prathama Charitam · Chapter 1",
        2: "Madhyama Charitam · Chapter 2",
        3: "Madhyama Charitam · Chapter 3",
        4: "Madhyama Charitam · Chapter 4",
        5: "Uttama Charitam · Chapter 5",
        6: "Uttama Charitam · Chapter 6",
        7: "Uttama Charitam · Chapter 7",
        8: "Uttama Charitam · Chapter 8",
        9: "Uttama Charitam · Chapter 9",
        10: "Uttama Charitam · Chapter 10",
        11: "Uttama Charitam · Chapter 11",
        12: "Uttama Charitam · Chapter 12",
        13: "Uttama Charitam · Chapter 13",
    }

    ch_pat = re.compile(r"^Chapter\s+(\d+)\s*:\s*(.+)$", re.I)
    chapter_lines: Dict[int, List[str]] = {n: [] for n in range(1, 14)}
    cur_ch = 0

    for p_idx in range(31, len(reader.pages)):
        txt = reader.pages[p_idx].extract_text() or ""
        for raw in txt.splitlines():
            s = clean_ocr_line(raw)
            if not s:
                if cur_ch > 0:
                    chapter_lines[cur_ch].append("")
                continue
            if s == "Devi Mahatmyam" or re.match(r"^\d+$", s):
                continue
            m = ch_pat.match(s)
            if m:
                ch_num = int(m.group(1))
                if 1 <= ch_num <= 13:
                    cur_ch = ch_num
                continue
            if cur_ch == 0:
                continue
            if re.match(r"^(Prathama|Madhyama|Uthama|Uttama)\s+Charith?am?$", s, re.I):
                continue
            if re.match(r"^\((First|Middle|The holy)\s+part|story\)$", s, re.I):
                continue
            if s.lower().startswith("pradhmao adhyaya"):
                continue
            chapter_lines[cur_ch].append(raw)

    chapters = []
    for ch_num in range(1, 14):
        sections = split_numbered_sections(chapter_lines[ch_num])
        chapters.append({
            "chapter": ch_num,
            "title": chapter_titles_clean[ch_num],
            "subtitle": charita_labels[ch_num],
            "sections": sections,
        })

    return {
        "id": "devi-mahatmyam",
        "title": "Devi Mahatmyam",
        "title_hi": "श्री दुर्गा सप्तशती (देवी माहात्म्यम्)",
        "subtitle": "13 Chapters · Durga Saptashati (700 Verses)",
        "author": "Sage Mārkandeya · Trans. P. R. Ramachander",
        "language": "English",
        "chapter_label": "Chapter",
        "chapters": chapters,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    builders = {
        "garuda-purana": extract_garuda_purana,
        "devi-bhagavatam": extract_devi_bhagavatam,
        "advaita-bodha-deepika": extract_advaita_bodha_deepika,
        "science-of-breath": extract_science_of_breath,
        "devi-mahatmyam": extract_devi_mahatmyam,
    }
    import sys
    requested = [a for a in sys.argv[1:] if a in builders] or list(builders.keys())
    for key in requested:
        data = builders[key]()
        out_path = OUT_DIR / f"{data['id']}.json"
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        total_sections = sum(len(c["sections"]) for c in data["chapters"])
        size_kb = out_path.stat().st_size / 1024
        print(
            f"[OK] {data['id']}: {len(data['chapters'])} chapters, "
            f"{total_sections} sections, {size_kb:.1f} KB -> {out_path}"
        )


if __name__ == "__main__":
    main()
