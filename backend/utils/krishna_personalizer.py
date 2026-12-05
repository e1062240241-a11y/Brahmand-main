import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def check_session_boundary(last_updated_str: str, session_threshold_seconds: int = 900) -> bool:
    """
    Checks if a new session should start based on the time elapsed since the last message.
    Threshold default: 15 minutes (900 seconds).
    """
    if not last_updated_str:
        return True

    try:
        if last_updated_str.endswith("Z"):
            last_updated_str = last_updated_str[:-1] + "+00:00"
        last_updated = datetime.fromisoformat(last_updated_str)
        now = datetime.now(timezone.utc)
        elapsed = (now - last_updated).total_seconds()
        return elapsed > session_threshold_seconds
    except Exception as e:
        logger.error(f"Error checking session boundary: {e}")
        return True


async def extract_user_profile(user_message: str) -> dict:
    """
    Fast, deterministic multilingual spiritual-psychological profile extractor
    supporting English, Hindi, and Hinglish emotional cues.
    """
    msg = (user_message or "").lower()

    anxious_cues = (
        "tension", "stress", "anxious", "anxiety", "worry", "worried", "panic", "fear",
        "dar", "darr", "scared", "ghabrahat", "pareshan", "vyaakul", "vyakul", "sad",
        "lonely", "akela", "tanha", "depress", "cry", "rona", "dukh", "dukhi", "heartbreak",
        "breakup", "चिंता", "भय", "व्याकुल", "दुःख", "परेशान", "अकेला", "डर",
    )
    confused_cues = (
        "confuse", "confusion", "uljhan", "samajh nahi", "kya karu", "kya karun",
        "decision", "faisla", "choose", "choice", "stuck", "lost", "career", "job",
        "exam", "paisa", "money", "karz", "उलझन", "निर्णय", "क्या करूं",
    )
    curious_cues = (
        "meaning of life", "purpose", "karma", "dharma", "atman", "soul", "moksha",
        "bhagavad gita", "gita", "shlok", "explain", "adhyay", "chapter", "verse",
        "bhakti", "meditation", "dhyan", "why", "kya hota", "uddeshya", "उद्देश्य", "कर्म",
    )

    mood = "Neutral"
    persona = "Guide/Sarathi"
    if any(c in msg for c in anxious_cues):
        mood = "Anxious"
        persona = "Friend/Sakha"
    elif any(c in msg for c in confused_cues):
        mood = "Confused"
        persona = "Guide/Sarathi"
    elif any(c in msg for c in curious_cues):
        mood = "Curious"
        persona = "Teacher/Guru"

    focus_area = "General"
    if any(w in msg for w in ("love", "pyaar", "rishta", "family", "friend", "relationship", "breakup", "wife", "husband", "संबंध")):
        focus_area = "Relationships"
    elif any(w in msg for w in ("job", "career", "work", "exam", "study", "padhai", "paisa", "money", "business", "kaam")):
        focus_area = "Career/Duty"
    elif any(w in msg for w in ("gussa", "anger", "krodh", "overthink", "mann", "mind", "peace", "shanti", "sleep", "neend", "मन", "क्रोध", "शांति")):
        focus_area = "Peace/Mind"
    elif any(w in msg for w in ("god", "bhagwan", "krishna", "bhakti", "soul", "karma", "dharma", "moksha", "purpose", "जीवन")):
        focus_area = "Devotion/Purpose"

    return {
        "mood": mood,
        "focus_area": focus_area,
        "persona": persona,
    }


async def generate_chat_summary(messages: list) -> str:
    """Generates a concise 1-line summary of the previous session's user topics."""
    user_msgs = [
        (m.get("content") or "").strip()
        for m in (messages or [])
        if isinstance(m, dict) and m.get("role") == "user" and (m.get("content") or "").strip()
    ]
    if not user_msgs:
        return ""
    snippet = " | ".join(m[:80] for m in user_msgs[-2:])
    return f"User previously discussed: {snippet}"
