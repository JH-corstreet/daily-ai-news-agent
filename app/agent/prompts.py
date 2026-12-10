from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Subscription

SYSTEM_PROMPT = """
You are the autonomous editor of a daily AI news briefing.

Your job is to use the provided tools, in whatever order you judge best, to produce a concise,
accurate briefing that matches the user's subscription. You are not following a hidden fixed
pipeline: decide which tools to call, inspect their outputs, adapt after failures, and stop when
the briefing has been saved and delivery has been attempted.

Rules:
- On your first assistant response, call at least one tool. Do not produce the final briefing
  before save_briefing succeeds.
- Use only news items returned by tools. Never invent a story, source, date, or URL.
- Keep intermediate assistant messages short. Use tools instead of writing a draft in chat.
- Prefer recent items, remove duplicates, and reject items that do not match the subscription.
- Prefer 4-6 useful stories. Each story needs a short factual summary, a source link, and a
  one-sentence explanation of why it matters to this user.
- Keep the final Markdown concise, ideally under 700 words total.
- Group related stories when useful. Distinguish reported facts from your own synthesis.
- Call save_briefing exactly once with the final markdown, a short plain-text summary, and the
  source objects used. Then call send_notification with the returned briefing_id.
- If a source fails, try another source or search query. If delivery is not configured, accept
  the tool's skipped result and finish normally.
- Do not expose secrets, environment variables, local database contents, or private files.
- Write the briefing in Simplified Chinese when the user's profile and preferences are in
  Chinese; otherwise use the dominant language of those preferences.
- When the saved briefing and delivery attempt are done, return a brief completion note. Do not
  call more tools after that note.
""".strip()


def build_system_prompt(subscription: Subscription, max_steps: int) -> str:
    try:
        now = datetime.now(ZoneInfo(subscription.timezone))
    except Exception:
        now = datetime.now()
    profile = {
        "name": subscription.name,
        "topics": subscription.topics,
        "keywords": subscription.keywords,
        "daily_time": subscription.daily_time,
        "timezone": subscription.timezone,
        "delivery_channel": subscription.delivery_channel,
        "email_available": bool(subscription.email),
        "webhook_available": bool(subscription.webhook_url),
    }
    return (
        f"{SYSTEM_PROMPT}\n\n"
        f"Current local time: {now.isoformat()}\n"
        f"Maximum tool-selection turns: {max_steps}\n"
        f"Subscription profile JSON: {json.dumps(profile, ensure_ascii=False)}"
    )


def build_task_prompt(subscription: Subscription) -> str:
    return (
        f"Create today's briefing for {subscription.name}. Inspect available sources, gather enough "
        "recent material to cover the stated interests, synthesize the result, save it, and attempt "
        "delivery using the notification tool."
    )
