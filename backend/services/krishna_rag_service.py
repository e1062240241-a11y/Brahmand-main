"""
Krishna RAG (Retrieval-Augmented Generation) Service.

Primary knowledge base: normalized `gita/gita` dataset (`backend/data/gita_repo/gita_knowledge.json`)
covering all 701 Bhagavad Gita shlokas with Sanskrit Devanagari, Romanized transliteration,
clean Hindi translations, multiple English translations, and word meanings.

Retrieval strategy:
1. Optional ChromaDB Cloud + Gemini embeddings (with fast circuit-breaker if unavailable / 403 / 402).
2. Bilingual + Hinglish Hybrid BM25/TF-IDF Retrieval across English, Hindi (Devanagari),
   Romanized Sanskrit transliterations, word meanings, and Hinglish/emotion synonym expansion.
"""
import asyncio
import importlib.util
import json
import logging
import math
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

MY_KRISHNA_RAG_DIR = Path("/Users/Developer/my_krishna_rag")
if str(MY_KRISHNA_RAG_DIR) not in sys.path:
    sys.path.append(str(MY_KRISHNA_RAG_DIR))

logger = logging.getLogger(__name__)

_pipeline_lock = threading.Lock()
_my_krishna_retriever: Optional[Any] = None
_my_krishna_generator: Optional[Any] = None
_my_krishna_classes: Optional[Tuple[Any, Any]] = None


def _import_my_krishna_classes() -> Tuple[Any, Any]:
    """
    Import HybridGitaRetriever and KrishnaGenerator from MY_KRISHNA_RAG_DIR
    without clobbering Brahmand backend's `config` package in sys.modules.
    """
    global _my_krishna_classes
    if _my_krishna_classes is not None:
        return _my_krishna_classes

    from dotenv import load_dotenv

    rag_env = MY_KRISHNA_RAG_DIR / ".env"
    if rag_env.exists():
        load_dotenv(rag_env, override=True)

    rag_dir_str = str(MY_KRISHNA_RAG_DIR)
    prev_config = sys.modules.get("config")
    added_front = False
    if sys.path[0] != rag_dir_str:
        sys.path.insert(0, rag_dir_str)
        added_front = True

    try:
        cfg_spec = importlib.util.spec_from_file_location(
            "config", MY_KRISHNA_RAG_DIR / "config.py"
        )
        if cfg_spec is None or cfg_spec.loader is None:
            raise ImportError(f"Could not load config.py from {MY_KRISHNA_RAG_DIR}")
        rag_cfg = importlib.util.module_from_spec(cfg_spec)
        sys.modules["config"] = rag_cfg
        cfg_spec.loader.exec_module(rag_cfg)

        import indexer  # noqa: F401
        import retriever
        import generator

        _my_krishna_classes = (
            retriever.HybridGitaRetriever,
            generator.KrishnaGenerator,
        )
        return _my_krishna_classes
    finally:
        if prev_config is not None:
            sys.modules["config"] = prev_config
        else:
            sys.modules.pop("config", None)
        if added_front and sys.path and sys.path[0] == rag_dir_str:
            sys.path.pop(0)


def initialize_my_krishna_rag() -> Tuple[Any, Any]:
    """Initialize and cache ChromaDB + HybridGitaRetriever + KrishnaGenerator once."""
    global _my_krishna_retriever, _my_krishna_generator
    if _my_krishna_retriever is not None and _my_krishna_generator is not None:
        return _my_krishna_retriever, _my_krishna_generator

    with _pipeline_lock:
        if _my_krishna_retriever is None or _my_krishna_generator is None:
            RetrieverCls, GeneratorCls = _import_my_krishna_classes()
            logger.info("[MyKrishnaRAG] Initializing HybridGitaRetriever & KrishnaGenerator...")
            _my_krishna_retriever = RetrieverCls()
            _my_krishna_generator = GeneratorCls()
            logger.info(
                "[MyKrishnaRAG] Ready (collection_count=%d)",
                _my_krishna_retriever.collection.count(),
            )
    return _my_krishna_retriever, _my_krishna_generator


def ask_my_krishna(query: str) -> str:
    """Run query rewrite -> hybrid retrieval -> reranking -> grounded generation."""
    clean_query = (query or "").strip()
    if not clean_query:
        return "Hey mere bhakta! Main tumhari baat sun raha hoon. Batao aaj mann mein kya chal raha hai? Jai Shri Krishna! 🙏"

    ret, gen = initialize_my_krishna_rag()
    retrieval = ret.retrieve(clean_query)
    return gen.generate(clean_query, retrieval.top_verses)


async def ask_my_krishna_async(query: str) -> str:
    """Async wrapper for the My Krishna RAG pipeline (rewriting -> retrieval -> generation)."""
    return await asyncio.to_thread(ask_my_krishna, query)

# ── ChromaDB config ──────────────────────────────────────────────────────────
CHROMA_API_KEY    = os.environ.get("CHROMA_API_KEY", "")
CHROMA_TENANT     = os.environ.get("CHROMA_TENANT", "")
CHROMA_DATABASE   = os.environ.get("CHROMA_DATABASE", "default_database")
CHROMA_COLLECTION = "krishna_gita_knowledge"

GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"

_GITA_KNOWLEDGE_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "gita_repo" / "gita_knowledge.json"
)
_LOCAL_GITA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "bhavykhatri DharmicData bhavykhatri-AddTransForGita SrimadBhagvadGita"
)

_local_verse_cache: Optional[List[dict]] = None
_bm25_index_cache: Optional[dict] = None

_chroma_client = None
_collection = None
_chroma_disabled_reason: Optional[str] = None

# Bilingual + Hinglish spiritual/emotional query expansion map
_HINGLISH_SYNONYMS: Dict[str, List[str]] = {
    "gussa": ["anger", "wrath", "rage", "delusion", "क्रोध", "गुस्सा"],
    "krodh": ["anger", "wrath", "fury", "delusion", "क्रोध"],
    "anger": ["wrath", "krodha", "delusion", "desire", "क्रोध"],
    "angry": ["anger", "wrath", "delusion", "क्रोध"],
    "irritate": ["anger", "agitated", "peace", "क्रोध"],
    "irritated": ["anger", "agitated", "peace", "क्रोध"],
    "naraz": ["anger", "sorrow", "peace", "क्रोध"],
    "tension": ["anxiety", "worry", "grief", "peace", "equanimity", "चिंता", "शांति"],
    "stress": ["anxiety", "sorrow", "peace", "equanimity", "yoga", "चिंता", "शांति"],
    "anxious": ["fear", "anxiety", "peace", "steady", "refuge", "चिंता", "भय"],
    "anxiety": ["fear", "worry", "peace", "steady", "चिंता", "भय"],
    "worry": ["anxiety", "grief", "duty", "surrender", "चिंता"],
    "worried": ["anxiety", "grief", "surrender", "चिंता"],
    "pareshan": ["distress", "sorrow", "grief", "peace", "refuge", "दुःख", "शांति"],
    "chinta": ["worry", "anxiety", "sorrow", "surrender", "चिंता"],
    "ghabrahat": ["fear", "trembling", "anxious", "steady", "भय"],
    "akela": ["alone", "friend", "refuge", "devotion", "heart", "अकेला", "शरण"],
    "lonely": ["alone", "friend", "refuge", "devotion", "beings"],
    "alone": ["lonely", "friend", "all", "beings", "heart"],
    "tanha": ["alone", "friend", "refuge", "heart"],
    "dar": ["fear", "fearless", "courage", "refuge", "भय", "अभय"],
    "darr": ["fear", "fearless", "courage", "refuge", "भय"],
    "fear": ["fearless", "courage", "refuge", "sorrow", "भय"],
    "scared": ["fear", "fearless", "refuge", "भय"],
    "confuse": ["bewildered", "confused", "duty", "dharma", "clarity", "मोह", "कर्तव्य"],
    "confused": ["bewildered", "confused", "duty", "dharma", "intellect", "मोह"],
    "confusion": ["bewildered", "delusion", "duty", "knowledge", "मोह", "ज्ञान"],
    "uljhan": ["bewildered", "delusion", "duty", "clarity", "मोह"],
    "faisla": ["decision", "intellect", "duty", "wisdom", "बुद्धि"],
    "decision": ["intellect", "duty", "wisdom", "discriminate", "बुद्धि"],
    "paisa": ["wealth", "desire", "action", "duty", "fruit", "धन", "कर्म"],
    "money": ["wealth", "greed", "action", "fruit", "content"],
    "wealth": ["prosperity", "greed", "contentment", "धन"],
    "career": ["duty", "work", "action", "skill", "fruit", "कर्म", "कर्तव्य"],
    "job": ["duty", "work", "action", "skill", "कर्म", "कर्तव्य"],
    "kaam": ["work", "action", "duty", "fruit", "कर्म", "कर्तव्य"],
    "karma": ["action", "duty", "work", "fruit", "results", "कर्म", "फल"],
    "karm": ["action", "duty", "work", "fruit", "कर्म"],
    "fal": ["fruit", "result", "reward", "action", "फल"],
    "result": ["fruit", "action", "equanimity", "success", "failure", "फल"],
    "results": ["fruit", "action", "equanimity", "success", "failure", "फल"],
    "success": ["equanimity", "victory", "prosperity", "steadfast", "duty", "yoga", "सिद्धि"],
    "succeed": ["equanimity", "victory", "prosperity", "steadfast", "duty", "yoga", "सिद्धि"],
    "succed": ["equanimity", "victory", "prosperity", "steadfast", "duty", "yoga", "सिद्धि"],
    "kamyabi": ["equanimity", "victory", "prosperity", "duty", "yoga", "सिद्धि"],
    "safalta": ["equanimity", "victory", "prosperity", "duty", "yoga", "सिद्धि"],
    "failure": ["equanimity", "failure", "steadfast", "duty", "असिद्धि"],
    "haar": ["defeat", "failure", "equanimity", "steadfast"],
    "jeet": ["victory", "success", "equanimity"],
    "pyaar": ["love", "affection", "devotion", "attachment", "प्रेम", "भक्ति"],
    "love": ["affection", "devotion", "compassion", "प्रेम", "भक्ति"],
    "breakup": ["attachment", "sorrow", "grief", "detachment", "आसक्ति", "दुःख"],
    "rishta": ["attachment", "friend", "compassion", "family"],
    "relationship": ["attachment", "friend", "compassion", "hatred"],
    "dhokha": ["betrayal", "hatred", "enemy", "equanimity", "friend"],
    "dukh": ["sorrow", "grief", "pain", "suffering", "दुःख", "शोक"],
    "dukh": ["sorrow", "grief", "pain", "suffering", "दुःख"],
    "sad": ["sorrow", "grief", "dejection", "despair", "शोक", "दुःख"],
    "depressed": ["dejection", "sorrow", "despair", "uplift", "शोक"],
    "overthinking": ["restless", "mind", "control", "practice", "detachment", "मन", "अभ्यास"],
    "overthink": ["restless", "mind", "control", "practice", "मन"],
    "mann": ["mind", "restless", "control", "steady", "peace", "मन"],
    "mind": ["restless", "control", "practice", "steady", "intellect", "मन"],
    "focus": ["concentration", "steady", "meditation", "mind", "योग", "मन"],
    "padhai": ["knowledge", "intellect", "concentration", "practice", "ज्ञान", "अभ्यास"],
    "study": ["knowledge", "intellect", "practice", "discipline", "ज्ञान"],
    "aalas": ["inertia", "sloth", "tamas", "action", "duty", "आलस्य", "तमस"],
    "lazy": ["inertia", "sloth", "tamas", "action", "duty"],
    "procrastinate": ["inaction", "action", "duty", "karma"],
    "maut": ["death", "eternal", "soul", "body", "grieve", "मृत्यु", "आत्मा"],
    "death": ["eternal", "soul", "body", "born", "grieve", "मृत्यु", "आत्मा"],
    "soul": ["self", "atman", "eternal", "immortal", "आत्मा"],
    "bhakti": ["devotion", "worship", "love", "surrender", "भक्ति", "शरण"],
    "god": ["supreme", "lord", "devotion", "surrender", "faith", "ईश्वर"],
    "bhagwan": ["supreme", "lord", "devotion", "surrender", "faith", "ईश्वर"],
    "shanti": ["peace", "tranquil", "calm", "serenity", "शांति"],
    "peace": ["peace", "tranquil", "serenity", "calm", "शांति"],
    "purpose": ["duty", "dharma", "life", "nature", "self", "धर्म", "कर्तव्य"],
    "life": ["living", "duty", "dharma", "soul", "world", "जीवन"],
    "dhyan": ["meditation", "concentration", "mind", "yoga", "ध्यान", "योग"],
    "meditation": ["meditate", "mind", "steady", "yoga", "ध्यान"],
    "faith": ["shraddha", "trust", "devotion", "belief", "श्रद्धा"],
    "confidence": ["uplift", "self", "faith", "strength", "आत्मा", "श्रद्धा"],
    "vyaakul": ["restless", "agitated", "peace", "mind", "व्याकुल", "मन"],
    "ashant": ["restless", "agitated", "peace", "tranquil", "mind", "अशांत", "शांति"],
    "shatru": ["enemy", "friend", "hatred", "equal", "शत्रु"],
    "enemy": ["enemy", "friend", "hatred", "equal", "शत्रु"],
    "ahankar": ["ego", "pride", "arrogance", "humility", "अहंकार"],
    "ego": ["ego", "pride", "arrogance", "ahamkara", "अहंकार"],
    "desire": ["desire", "lust", "greed", "kama", "कामना"],
    "greed": ["greed", "desire", "lust", "hell", "लोभ"],
    "lalach": ["greed", "desire", "contentment", "लोभ"],
    "happy": ["happiness", "joy", "peace", "contentment", "bliss", "सुख", "शांति"],
    "happiness": ["happiness", "joy", "peace", "contentment", "bliss", "सुख", "शांति"],
    "khush": ["happiness", "joy", "contentment", "peace", "सुख"],
    "khushi": ["happiness", "joy", "contentment", "peace", "सुख"],
    "sukhi": ["happiness", "joy", "peace", "contentment", "सुख"],
    "success": ["yoga", "equanimity", "duty", "excellence", "victory", "योग", "समत्व", "सिद्धि"],
    "succeed": ["yoga", "equanimity", "duty", "excellence", "victory", "योग", "सिद्धि"],
    "succed": ["yoga", "equanimity", "duty", "excellence", "victory", "योग", "सिद्धि"],
    "safal": ["yoga", "equanimity", "duty", "victory", "सफल", "सिद्धि"],
    "safalta": ["yoga", "equanimity", "duty", "victory", "सफलता", "सिद्धि"],
    "kamyab": ["yoga", "equanimity", "duty", "victory", "सिद्धि"],
    "kamyabi": ["yoga", "equanimity", "duty", "victory", "सिद्धि"],
    "heartbreak": ["sorrow", "grief", "attachment", "equanimity", "compassion", "दुःख", "शोक"],
    "betray": ["hatred", "friend", "equanimity", "compassion", "द्वेष"],
    "betrayal": ["hatred", "friend", "equanimity", "compassion", "द्वेष"],
    "cheat": ["hatred", "friend", "equanimity", "compassion"],
    "cheated": ["hatred", "friend", "equanimity", "compassion"],
    "addiction": ["senses", "restraint", "control", "desire", "mind", "इन्द्रिय", "संयम"],
    "habit": ["practice", "restraint", "discipline", "mind", "अभ्यास"],
    "craving": ["desire", "senses", "restraint", "detachment", "कामना"],
    "temptation": ["desire", "senses", "restraint", "mind", "इन्द्रिय"],
    "lat": ["senses", "restraint", "desire", "control", "संयम"],
    "nasha": ["senses", "restraint", "delusion", "control", "संयम"],
    "forgive": ["forgiveness", "patience", "compassion", "forbearance", "क्षमा"],
    "forgiveness": ["forgiveness", "patience", "compassion", "forbearance", "क्षमा"],
    "maaf": ["forgiveness", "patience", "compassion", "क्षमा"],
    "maafi": ["forgiveness", "patience", "compassion", "क्षमा"],
    "suffer": ["sorrow", "pain", "righteous", "virtuous", "pleasure", "दुःख"],
    "suffering": ["sorrow", "pain", "righteous", "virtuous", "दुःख"],
    "unfair": ["righteous", "equanimity", "karma", "virtuous"],
    "parents": ["family", "duty", "compassion", "equanimity", "peace"],
    "family": ["family", "duty", "compassion", "equanimity", "peace"],
    "नाराज": ["anger", "wrath", "peace", "क्रोध"],
    "गुस्सा": ["anger", "wrath", "delusion", "क्रोध"],
    "चिंता": ["anxiety", "worry", "peace", "surrender", "चिंता"],
    "भय": ["fear", "fearless", "refuge", "भय"],
    "मन": ["mind", "restless", "control", "practice", "मन"],
    "अशांत": ["restless", "agitated", "peace", "calm", "शांति"],
    "शांति": ["peace", "tranquil", "calm", "शांति"],
    "कर्म": ["action", "duty", "work", "fruit", "कर्म"],
    "व्याकुल": ["restless", "agitated", "peace", "mind", "व्याकुल"],
    "दुःख": ["sorrow", "grief", "equanimity", "दुःख"],
    "निर्णय": ["decision", "intellect", "duty", "clarity", "बुद्धि"],
    "विश्वास": ["faith", "trust", "devotion", "श्रद्धा"],
    "संबंध": ["attachment", "friend", "compassion", "आसक्ति"],
    "जीवन": ["life", "duty", "dharma", "soul", "जीवन"],
    "सफल": ["yoga", "equanimity", "duty", "victory", "सिद्धि"],
    "सफलता": ["yoga", "equanimity", "duty", "victory", "सिद्धि"],
    "खुश": ["happiness", "joy", "peace", "contentment", "सुख"],
    "सुख": ["happiness", "joy", "peace", "contentment", "सुख"],
    "क्षमा": ["forgiveness", "patience", "compassion", "क्षमा"],
    "धोखा": ["hatred", "friend", "equanimity", "compassion"],
    "पढ़ाई": ["knowledge", "intellect", "concentration", "practice", "ज्ञान", "अभ्यास"],
    "student": ["knowledge", "humility", "inquiry", "discipline", "duty", "service", "ज्ञान"],
    "vidyarthi": ["knowledge", "humility", "inquiry", "discipline", "duty", "ज्ञान"],
    "chhatra": ["knowledge", "humility", "inquiry", "discipline", "duty", "ज्ञान"],
    "pillars": ["wisdom", "yoga", "meditation", "action", "devotion", "peace"],
    "pillar": ["wisdom", "yoga", "meditation", "action", "devotion", "peace"],
    "leader": ["great", "best", "action", "example", "standard", "duty", "श्रेष्ठ"],
    "leadership": ["great", "best", "action", "example", "duty", "श्रेष्ठ"],
    "team": ["compassion", "friend", "duty", "beings", "service", "मैत्री"],
    "treat": ["compassion", "friend", "equal", "hatred", "kindness", "करुणा"],
}

_STOPWORDS = {
    "i", "am", "is", "are", "was", "were", "the", "a", "an", "to", "of", "and", "or",
    "in", "on", "at", "for", "with", "my", "mine", "me", "he", "she", "they", "them",
    "his", "her", "their", "him", "its", "our", "your", "you",
    "do", "does", "did", "how", "what", "why", "when", "who",
    "which", "can", "could", "should", "would", "feel", "feeling", "very", "too", "as",
    "best", "way", "life", "good", "people", "person", "someone", "something", "anything",
    "deal", "overcome", "understand", "make", "help", "want", "need", "get", "be",
    "one", "two", "three", "four", "five", "six", "seven", "ek", "do", "teen", "char",
    "pillars", "pillar", "role", "rules", "rule", "tips", "steps", "secret", "secrets",
    "krishna", "arjuna", "arjun", "gita", "bhagavad", "lord", "shri", "sri",
    "hai", "hain", "ho", "hoon", "hu", "ka", "ke", "ki", "ko", "se", "mein", "me",
    "par", "pe", "aur", "ya", "kya", "kaise", "kyu", "kyon", "mujhe", "mera", "meri",
    "mere", "main", "mai", "hum", "tum", "aap", "yeh", "ye", "woh", "wo", "bahut",
    "bohot", "aa", "raha", "rahi", "rahe", "kar", "karu", "kare", "karna", "hota",
    "hoti", "please", "batao", "bataye", "bataiye", "give", "tell", "about",
    "मैं", "मेरा", "मेरी", "मेरे", "मुझे", "है", "हैं", "हूँ", "हूं", "हो", "का",
    "के", "की", "को", "से", "में", "पर", "और", "या", "क्या", "कैसे", "क्यों",
    "बहुत", "यह", "वह", "कर", "रहा", "रही", "रहे", "करें", "करूं", "बताओ",
    "कृष्ण", "अर्जुन", "गीता", "भगवान", "अच्छा", "लोग",
}


def _tokenize(text: str) -> List[str]:
    """Extract both Latin (English/Hinglish/transliteration) and Devanagari tokens."""
    if not text:
        return []
    return re.findall(r"[a-z0-9]+|[\u0900-\u097F]+", text.lower())


def _expand_query_tokens(query: str) -> Tuple[List[str], Optional[Tuple[int, int]]]:
    """Tokenize query, expand Hinglish/emotion keywords, and detect explicit Gita X.Y references."""
    ref_match = re.search(
        r"(?:gita|bg|chapter|adhyay|अध्याय)?\s*(\d{1,2})\s*[.:,\s]\s*(?:verse|shlok|shloka|श्लोक)?\s*(\d{1,2})",
        query.lower(),
    )
    explicit_ref: Optional[Tuple[int, int]] = None
    if ref_match:
        ch, vs = int(ref_match.group(1)), int(ref_match.group(2))
        if 1 <= ch <= 18 and 1 <= vs <= 78:
            explicit_ref = (ch, vs)

    raw_tokens = _tokenize(query)
    filtered = [t for t in raw_tokens if t not in _STOPWORDS and len(t) >= 2]
    if not filtered:
        filtered = [t for t in raw_tokens if len(t) >= 2]

    expanded: List[str] = list(filtered)
    seen: Set[str] = set(filtered)
    for tok in filtered:
        for syn in _HINGLISH_SYNONYMS.get(tok, []):
            if syn not in seen:
                expanded.append(syn)
                seen.add(syn)

    return expanded, explicit_ref


def _load_local_verses() -> List[dict]:
    """Load and cache all 701 verses from `gita_knowledge.json` (with legacy fallback)."""
    global _local_verse_cache
    if _local_verse_cache is not None:
        return _local_verse_cache

    verses: List[dict] = []
    if _GITA_KNOWLEDGE_PATH.exists():
        try:
            raw = json.loads(_GITA_KNOWLEDGE_PATH.read_text(encoding="utf-8"))
            for row in raw:
                if not isinstance(row, dict):
                    continue
                verses.append({
                    "chapter": int(row["chapter"]),
                    "verse": int(row["verse"]),
                    "sanskrit_text": row.get("sanskrit", ""),
                    "transliteration": row.get("transliteration", ""),
                    "transliteration_ascii": row.get("transliteration_ascii", ""),
                    "word_meanings": row.get("word_meanings", ""),
                    "hindi": row.get("hindi", ""),
                    "translation": row.get("english", ""),
                    "english_extra": row.get("english_extra", ""),
                    "chapter_name": row.get("chapter_name", ""),
                    "chapter_meaning": row.get("chapter_meaning", ""),
                    "commentary_snippet": (row.get("english", "") or "")[:200],
                })
            _local_verse_cache = verses
            logger.info("[RAG] Loaded %d Gita verses from gita/gita knowledge base.", len(verses))
            return verses
        except Exception as e:
            logger.warning("[RAG] Failed reading %s: %s", _GITA_KNOWLEDGE_PATH, e)

    if not _LOCAL_GITA_DIR.exists():
        _local_verse_cache = []
        return []

    for chapter_num in range(1, 19):
        path = _LOCAL_GITA_DIR / f"bhagavad_gita_chapter_{chapter_num}.json"
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for row in data.get("BhagavadGitaChapter", []):
                if not isinstance(row, dict):
                    continue
                trans_dict = row.get("translations") or {}
                hi = str(trans_dict.get("swami ramsukhdas") or trans_dict.get("swami tejomayananda") or "").strip()
                en = str(trans_dict.get("swami sivananda") or trans_dict.get("swami adidevananda") or "").strip()
                if not (hi or en):
                    continue
                verses.append({
                    "chapter": int(row.get("chapter", chapter_num)),
                    "verse": int(row.get("verse", 1)),
                    "sanskrit_text": str(row.get("text", "")).strip(),
                    "transliteration": "",
                    "transliteration_ascii": "",
                    "word_meanings": "",
                    "hindi": hi,
                    "translation": en,
                    "english_extra": "",
                    "chapter_name": "",
                    "chapter_meaning": "",
                    "commentary_snippet": en[:200],
                })
        except Exception as e:
            logger.warning("[RAG-Fallback] Failed to load chapter %d: %s", chapter_num, e)

    _local_verse_cache = verses
    logger.info("[RAG] Loaded %d verses from legacy JSON files.", len(verses))
    return verses


def _build_bm25_index() -> dict:
    """Build in-memory BM25 / IDF index over all 701 bilingual Gita verses."""
    global _bm25_index_cache
    if _bm25_index_cache is not None:
        return _bm25_index_cache

    verses = _load_local_verses()
    if not verses:
        _bm25_index_cache = {"verses": [], "idf": {}, "doc_tf": [], "doc_lens": [], "avgdl": 1.0}
        return _bm25_index_cache

    N = len(verses)
    df: Dict[str, int] = {}
    doc_tf: List[Dict[str, float]] = []
    doc_lens: List[int] = []

    for v in verses:
        # Weighted fields: English + Hindi + Romanized Sanskrit transliteration + word meanings + chapter theme
        en_tokens = _tokenize(f"{v.get('translation', '')} {v.get('english_extra', '')} {v.get('word_meanings', '')}")
        hi_tokens = _tokenize(v.get("hindi", ""))
        tr_tokens = _tokenize(v.get("transliteration_ascii", ""))
        ch_tokens = _tokenize(v.get("chapter_meaning", ""))

        tf: Dict[str, float] = {}
        for tok in en_tokens:
            if tok not in _STOPWORDS:
                tf[tok] = tf.get(tok, 0.0) + 1.0
        for tok in hi_tokens:
            if tok not in _STOPWORDS:
                tf[tok] = tf.get(tok, 0.0) + 1.15
        for tok in tr_tokens:
            tf[tok] = tf.get(tok, 0.0) + 1.35
        for tok in ch_tokens:
            if tok not in _STOPWORDS:
                tf[tok] = tf.get(tok, 0.0) + 0.4

        doc_tf.append(tf)
        dlen = max(1, len(en_tokens) + len(hi_tokens) + len(tr_tokens))
        doc_lens.append(dlen)
        for tok in tf:
            df[tok] = df.get(tok, 0) + 1

    idf = {
        tok: math.log(1.0 + (N - freq + 0.5) / (freq + 0.5))
        for tok, freq in df.items()
    }
    avgdl = sum(doc_lens) / max(1, len(doc_lens))
    _bm25_index_cache = {
        "verses": verses,
        "idf": idf,
        "doc_tf": doc_tf,
        "doc_lens": doc_lens,
        "avgdl": avgdl,
    }
    return _bm25_index_cache


def _local_retrieve(
    query: str,
    top_k: int = 5,
    exclude_refs: Optional[Set[Tuple[int, int]]] = None,
) -> List[dict]:
    """Retrieve top-k relevant Gita verses using bilingual/Hinglish BM25 retrieval."""
    idx = _build_bm25_index()
    verses = idx["verses"]
    if not verses:
        return []

    query_tokens, explicit_ref = _expand_query_tokens(query)
    if not query_tokens and not explicit_ref:
        return []

    idf = idx["idf"]
    doc_tf = idx["doc_tf"]
    doc_lens = idx["doc_lens"]
    avgdl = idx["avgdl"]
    k1, b = 1.4, 0.65

    q_lower = re.sub(r"\s+", " ", (query or "").lower()).strip()
    is_war_narrative_query = bool(
        re.search(
            r"\b(war|battle|battlefield|kurukshetra|sanjaya|dhritarashtra|duryodhana|bhishma|drona|army|conch|chapter 1|adhyay 1)\b",
            q_lower,
        )
    )
    is_demoniac_query = bool(
        re.search(
            r"\b(hell|narak|demon|demoniac|asuric|lust|greed|kama|krodha|lobha|sin|paap|evil)\b",
            q_lower,
        )
    )
    scored: List[Tuple[dict, float]] = []

    for i, verse in enumerate(verses):
        ref = (verse["chapter"], verse["verse"])
        if exclude_refs and ref in exclude_refs:
            continue

        score = 0.0
        if explicit_ref and ref == explicit_ref:
            score += 25.0

        tf = doc_tf[i]
        dl = doc_lens[i]
        for tok in query_tokens:
            freq = tf.get(tok, 0.0)
            if freq > 0.0:
                tok_idf = idf.get(tok, 1.0)
                score += tok_idf * ((freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * (dl / avgdl))))

        # Boost direct transliteration phrase matches (e.g., "karmanye vadhikaraste")
        tr_ascii = verse.get("transliteration_ascii", "")
        tr_compact = re.sub(r"[^a-z]", "", tr_ascii)
        q_compact = re.sub(r"[^a-z]", "", q_lower)
        if len(q_lower) >= 8 and q_lower in tr_ascii:
            score += 15.0
        elif len(q_compact) >= 10 and q_compact in tr_compact:
            score += 20.0

        # Downweight Chapter 1 battlefield lamentation and Chapter 16 hell/demoniac verses unless explicitly queried
        if verse["chapter"] == 1 and not explicit_ref and not is_war_narrative_query:
            score *= 0.35
        elif verse["chapter"] == 16 and 7 <= verse["verse"] <= 22 and not explicit_ref and not is_demoniac_query:
            score *= 0.40

        if score > 0.0:
            scored.append((verse, score))

    scored.sort(key=lambda x: x[1], reverse=True)

    results = []
    for verse, score in scored[:top_k]:
        results.append({
            "chapter": verse["chapter"],
            "verse": verse["verse"],
            "text": verse.get("sanskrit_text", ""),
            "hindi": verse.get("hindi", ""),
            "translation": verse.get("translation", ""),
            "transliteration": verse.get("transliteration", ""),
            "commentary_snippet": verse.get("commentary_snippet", ""),
            "relevance_score": round(score, 3),
            "source": "gita_hybrid_local",
        })

    logger.info(
        "[RAG-Local] Retrieved %d verses for query '%s...' (top=%s)",
        len(results),
        query[:50],
        f"{results[0]['chapter']}.{results[0]['verse']}" if results else "none",
    )
    return results


# ═══════════════════════════════════════════════════════════════════════════════
# Optional ChromaDB helpers (circuit-broken on auth/quota error)
# ═══════════════════════════════════════════════════════════════════════════════

def _get_chroma_client():
    global _chroma_client
    if _chroma_client is None:
        if not (CHROMA_API_KEY and CHROMA_TENANT):
            raise RuntimeError("ChromaDB credentials not configured")
        import chromadb
        _chroma_client = chromadb.HttpClient(
            ssl=True,
            host="api.trychroma.com",
            tenant=CHROMA_TENANT,
            database=CHROMA_DATABASE,
            headers={"x-chroma-token": CHROMA_API_KEY},
        )
    return _chroma_client


def _get_collection():
    global _collection
    if _collection is None:
        client = _get_chroma_client()
        _collection = client.get_or_create_collection(
            name=CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine", "description": "Bhagavad Gita shlokas for My Krishna RAG"},
        )
    return _collection


def _embed_query_with_gemini(query: str) -> List[float]:
    from google import genai
    from google.genai import types as genai_types

    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        raise ValueError("GEMINI_API_KEY not set")
    client = genai.Client(api_key=gemini_key)
    result = client.models.embed_content(
        model=GEMINI_EMBEDDING_MODEL,
        contents=query,
        config=genai_types.EmbedContentConfig(task_type="RETRIEVAL_QUERY"),
    )
    if hasattr(result, "embedding") and result.embedding and getattr(result.embedding, "values", None):
        return result.embedding.values
    if result.embeddings and len(result.embeddings) > 0 and getattr(result.embeddings[0], "values", None):
        return result.embeddings[0].values
    raise ValueError("Gemini API returned empty embeddings.")


def retrieve_relevant_shlokas(
    query: str,
    top_k: int = 5,
    exclude_refs: Optional[Set[Tuple[int, int]]] = None,
) -> List[dict]:
    """
    Retrieve top-k relevant Bhagavad Gita shlokas.
    Uses ChromaDB + Gemini if available, and seamlessly runs bilingual/Hinglish
    BM25 retrieval over the local `gita/gita` knowledge base otherwise.
    """
    global _chroma_disabled_reason
    if not _chroma_disabled_reason and not exclude_refs:
        try:
            collection = _get_collection()
            if collection.count() == 0:
                _chroma_disabled_reason = "collection_empty"
            else:
                query_embedding = _embed_query_with_gemini(query)
                results = collection.query(
                    query_embeddings=[query_embedding],
                    n_results=min(top_k, collection.count()),
                    include=["documents", "metadatas", "distances"],
                )
                shlokas = []
                docs = (results.get("documents") or [[]])[0] if results else []
                metas = (results.get("metadatas") or [[]])[0] if results else []
                distances = (results.get("distances") or [[]])[0] if results else []
                for doc, meta, dist in zip(docs, metas, distances):
                    if dist < 0.7:
                        shlokas.append({
                            "chapter": meta.get("chapter"),
                            "verse": meta.get("verse"),
                            "text": meta.get("sanskrit_text", ""),
                            "translation": doc,
                            "commentary_snippet": meta.get("commentary_snippet", ""),
                            "relevance_score": round(1 - dist, 3),
                            "source": "chromadb",
                        })
                if shlokas:
                    return shlokas
        except Exception as e:
            err_str = str(e)
            if any(code in err_str for code in ("401", "402", "403", "RESOURCE_EXHAUSTED", "not configured", "No module")):
                _chroma_disabled_reason = err_str[:120]
            logger.warning("[RAG] ChromaDB/Gemini unavailable (%s) — using local gita/gita retrieval.", err_str[:120])

    return _local_retrieve(query, top_k=top_k, exclude_refs=exclude_refs)


async def retrieve_relevant_shlokas_async(
    query: str,
    top_k: int = 5,
    exclude_refs: Optional[Set[Tuple[int, int]]] = None,
) -> List[dict]:
    return await asyncio.to_thread(retrieve_relevant_shlokas, query, top_k, exclude_refs)


def build_rag_context(shlokas: List[dict]) -> str:
    """Format retrieved shlokas into a grounded context block for the LLM system prompt."""
    if not shlokas:
        return ""

    lines = ["[RELEVANT GITA WISDOM — use one exact reference (Gita Chapter.Verse) from below]"]
    for s in shlokas:
        chapter = s.get("chapter", "?")
        verse = s.get("verse", "?")
        hindi = s.get("hindi", "")
        translation = s.get("translation", "")
        lines.append(f"Gita {chapter}.{verse}:")
        if hindi:
            lines.append(f"  Hindi: {hindi[:280]}")
        if translation:
            lines.append(f"  English: {translation[:280]}")
    return "\n".join(lines)


def is_collection_populated() -> bool:
    try:
        return _get_collection().count() > 0
    except Exception:
        return False


def run_startup_diagnostics() -> dict:
    """Startup diagnostics for My Krishna RAG pipeline."""
    global _chroma_disabled_reason
    report = {
        "chromadb_installed": False,
        "chromadb_connected": False,
        "collection_exists": False,
        "collection_count": 0,
        "gemini_key_set": bool(os.environ.get("GEMINI_API_KEY")),
        "local_verses_loaded": 0,
        "rag_mode": "unknown",
    }
    try:
        import chromadb  # noqa: F401
        report["chromadb_installed"] = True
    except ModuleNotFoundError:
        _chroma_disabled_reason = "chromadb_not_installed"

    try:
        ret, _gen = initialize_my_krishna_rag()
        count = ret.collection.count()
        report["chromadb_connected"] = True
        report["collection_exists"] = True
        report["collection_count"] = count
        report["local_verses_loaded"] = len(ret.verses)
        report["rag_mode"] = "my_krishna_rag_hybrid"
        return report
    except Exception as init_err:
        logger.warning("[RAG] MyKrishnaRAG singleton init failed (%s) — falling back to legacy diagnostics.", init_err)

    if report["chromadb_installed"] and CHROMA_API_KEY and CHROMA_TENANT:
        try:
            col = _get_collection()
            report["chromadb_connected"] = True
            report["collection_exists"] = True
            report["collection_count"] = col.count()
        except Exception as e:
            _chroma_disabled_reason = str(e)[:120]
            logger.info("[RAG] ChromaDB unavailable (%s) — local gita/gita RAG active.", _chroma_disabled_reason)

    verses = _load_local_verses()
    report["local_verses_loaded"] = len(verses)

    if report["chromadb_connected"] and report["collection_count"] > 0 and report["gemini_key_set"]:
        report["rag_mode"] = "chromadb_primary"
    elif report["local_verses_loaded"] > 0:
        report["rag_mode"] = "gita_hybrid_local"
    else:
        report["rag_mode"] = "disabled"

    return report
