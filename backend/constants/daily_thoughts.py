"""Shared curated daily thoughts sourced from sacred scriptures."""
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

IST = timezone(timedelta(hours=5, minutes=30))

DAILY_THOUGHTS: List[Dict[str, str]] = [
    {
        "book_hi": "श्रीमद्भगवद्गीता",
        "book_en": "Bhagavad Gita",
        "ref_hi": "अध्याय २ · श्लोक ४७",
        "ref_en": "Bhagavad Gita 2.47",
        "route": "/library/bhagavad-gita-3d",
        "original": "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन।",
        "hi": "तेरा अधिकार केवल कर्म करने में ही है, उसके फलों में कभी नहीं। निष्काम भाव से अपना कर्तव्य कर।",
        "en": "You have a right to perform your prescribed duty alone, never to the fruits of action.",
    },
    {
        "book_hi": "श्रीरामचरितमानस",
        "book_en": "Ramcharitmanas",
        "ref_hi": "बालकाण्ड · चौपाई",
        "ref_en": "Ramcharitmanas · Bala Kanda",
        "route": "/library/ramcharitmanas",
        "original": "बंदउ गुरु पद पदुम परागा। सुरुचि सुबास सरस अनुरागा॥",
        "hi": "श्री गुरु महाराज के चरण कमलों की रज सुरुचि, सुगंध और शुद्ध भक्ति से परिपूर्ण है।",
        "en": "Bow to the wisdom of your preceptor, fragrant and filled with pure devotion and love.",
    },
    {
        "book_hi": "वाल्मीकि रामायण",
        "book_en": "Valmiki Ramayana",
        "ref_hi": "बालकाण्ड · सर्ग १",
        "ref_en": "Valmiki Ramayana · Bala Kanda",
        "route": "/library/ramayan",
        "original": "सत्यमेवेश्वरो लोके सत्ये धर्मः सदाश्रितः।",
        "hi": "संसार में सत्य ही ईश्वर है और धर्म सदैव सत्य के आश्रित रहता है।",
        "en": "Truth alone is the Lord in this world; righteousness ever rests upon truth.",
    },
    {
        "book_hi": "उपनिषद",
        "book_en": "Upanishads",
        "ref_hi": "शान्ति मन्त्र",
        "ref_en": "Upanishads · Shanti Mantra",
        "route": "/library/upanishads",
        "original": "ॐ सह नाववतु। सह नौ भुनक्तु। सह वीर्यं करवावहै।",
        "hi": "ईश्वर हम दोनों की साथ रक्षा करें, पोषण करें और हमारी विद्या तेजस्वी हो।",
        "en": "May we protect and nourish each other together, and may our shared wisdom shine.",
    },
    {
        "book_hi": "श्रीमद्भगवद्गीता",
        "book_en": "Bhagavad Gita",
        "ref_hi": "अध्याय ९ · श्लोक २२",
        "ref_en": "Bhagavad Gita 9.22",
        "route": "/library/bhagavad-gita-3d",
        "original": "अनन्याश्चिन्तयन्तो मां ये जनाः पर्युपासते।",
        "hi": "जो भक्त अनन्य भाव से ईश्वर का चिंतन करते हैं, उनका योगक्षेम स्वयं ईश्वर वहन करते हैं।",
        "en": "For those who worship with single-minded devotion, the Divine personally looks after their well-being.",
    },
    {
        "book_hi": "महाभारत",
        "book_en": "Mahabharata",
        "ref_hi": "शान्ति पर्व",
        "ref_en": "Mahabharata · Shanti Parva",
        "route": "/library/mahabharata",
        "original": "अहिंसा परमो धर्मः धर्मो रक्षति रक्षितः।",
        "hi": "अहिंसा ही परम धर्म है और धर्म की रक्षा करने वाले की रक्षा धर्म स्वयं करता है।",
        "en": "Non-violence is the highest virtue, and righteousness ever protects those who uphold dharma.",
    },
    {
        "book_hi": "श्रीमद्भगवद्गीता",
        "book_en": "Bhagavad Gita",
        "ref_hi": "अध्याय २ · श्लोक ४८",
        "ref_en": "Bhagavad Gita 2.48",
        "route": "/library/bhagavad-gita-3d",
        "original": "योगस्थः कुरु कर्माणि सङ्गं त्यक्त्वा धनञ्जय।",
        "hi": "आसक्ति त्यागकर सफलता और असफलता में समभाव रखकर कर्म करना ही योग है।",
        "en": "Perform your duty equipoised, remaining steady in both success and failure — that evenness is Yoga.",
    },
]


def get_thought_of_the_day(offset: int = 0, now_utc: Optional[datetime] = None) -> Dict[str, str]:
    """Return a deterministic Thought of the Day based on the IST calendar day."""
    now_ist = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    day_of_year = now_ist.timetuple().tm_yday
    idx = (day_of_year + offset) % len(DAILY_THOUGHTS)
    return DAILY_THOUGHTS[idx]
