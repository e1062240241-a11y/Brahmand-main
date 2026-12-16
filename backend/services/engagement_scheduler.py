"""Engagement Scheduler Service for daily spiritual nudges & habit loops."""
import logging
from typing import Dict, Optional
from constants.daily_thoughts import get_dhanu_sankranti_gita_window, get_thought_of_the_day
from services.push_notification_service import PushNotificationService

logger = logging.getLogger(__name__)


class EngagementSchedulerService:
    @staticmethod
    async def send_daily_spiritual_nudge(
        fcm_token: str,
        user_language: str = "en",
        data: Optional[Dict[str, str]] = None,
    ) -> Optional[str]:
        """Send daily time-based Thought of the Day & panchang nudge respecting user language."""
        thought = get_thought_of_the_day()
        dhanu_window = get_dhanu_sankranti_gita_window()

        if dhanu_window:
            day_num = dhanu_window["day_number"]
            total_days = dhanu_window["total_days"]
            days_left = dhanu_window["days_remaining"]
            title_en = f"Dhanu Sankranti · Day {day_num}/{total_days} · Bhagavad Gita ✨"
            title_hi = f"धनु संक्रांति · दिन {day_num}/{total_days} · श्रीमद्भगवद्गीता ✨"
            body_en = (
                f"Dhanu Sankranti begins today! Read Bhagavad Gita for the next {total_days} days in Brahmand Library. “{thought['en']}” 🙏"
                if day_num == 1
                else f"Dhanu Sankranti Sankalp ({days_left} of {total_days} days left): Read Bhagavad Gita in Brahmand Library. “{thought['en']}” 🙏"
            )
            body_hi = (
                f"धनु संक्रांति से अगले {total_days} दिन ब्रह्माण्ड पुस्तकालय में श्रीमद्भगवद्गीता का पाठ करें। “{thought['hi']}” 🙏"
                if day_num == 1
                else f"धनु संक्रांति गीता संकल्प (शेष {days_left}/{total_days} दिन): ब्रह्माण्ड पुस्तकालय में श्रीमद्भगवद्गीता पढ़ें। “{thought['hi']}” 🙏"
            )
            target_route = "/library/bhagavad-gita-3d"
        else:
            title_en = f"Thought of the Day · {thought['book_en']} ✨"
            title_hi = f"आज का पावन विचार · {thought['book_hi']} ✨"
            body_en = f"“{thought['en']}” — Start your day with auspicious Panchang & darshan 🙏"
            body_hi = f"“{thought['hi']}” — आज की शुभ तिथियों और दर्शन के साथ दिन की शुरुआत करें 🙏"
            target_route = "/panchang"

        is_hi = user_language == "hi"
        title = title_hi if is_hi else title_en
        body = body_hi if is_hi else body_en

        payload = {
            "type": "daily_nudge",
            "target": target_route,
            "route": target_route,
            "thought_route": thought["route"],
            "title_en": title_en,
            "title_hi": title_hi,
            "body_en": body_en,
            "body_hi": body_hi,
            **(data or {}),
        }
        return PushNotificationService.send_notification(
            token=fcm_token,
            title=title,
            body=body,
            data=payload,
            channel_id="default",
        )
