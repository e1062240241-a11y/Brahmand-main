"""Engagement Scheduler Service for daily spiritual nudges & habit loops."""
import logging
from typing import Dict, Optional
from constants.daily_thoughts import get_thought_of_the_day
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
        title_en = f"Thought of the Day · {thought['book_en']} ✨"
        title_hi = f"आज का पावन विचार · {thought['book_hi']} ✨"
        body_en = f"“{thought['en']}” — Start your day with auspicious Panchang & darshan 🙏"
        body_hi = f"“{thought['hi']}” — आज की शुभ तिथियों और दर्शन के साथ दिन की शुरुआत करें 🙏"

        is_hi = user_language == "hi"
        title = title_hi if is_hi else title_en
        body = body_hi if is_hi else body_en

        payload = {
            "type": "daily_nudge",
            "target": "/panchang",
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
