from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import Settings
from app.db import Repository
from app.models import Subscription
from app.service import AgentService

logger = logging.getLogger(__name__)


class BriefingScheduler:
    def __init__(self, settings: Settings, repository: Repository, service: AgentService):
        self.settings = settings
        self.repository = repository
        self.service = service
        self.scheduler = AsyncIOScheduler()
        self.started = False

    def start(self) -> None:
        if self.started or not self.settings.scheduler_enabled:
            return
        self.scheduler.start()
        self.started = True
        for subscription in self.repository.list_subscriptions(active_only=True):
            self.sync(subscription)

    def shutdown(self) -> None:
        if self.started:
            self.scheduler.shutdown(wait=False)
            self.started = False

    def sync(self, subscription: Subscription) -> None:
        if not self.started:
            return
        job_id = self._job_id(subscription.id)
        if not subscription.active:
            self.remove(subscription.id)
            return
        hour, minute = (int(part) for part in subscription.daily_time.split(":", 1))
        trigger = CronTrigger(
            hour=hour,
            minute=minute,
            timezone=ZoneInfo(subscription.timezone),
        )
        self.scheduler.add_job(
            self._run_subscription,
            trigger=trigger,
            args=[subscription.id],
            id=job_id,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )

    def remove(self, subscription_id: int) -> None:
        if not self.started:
            return
        try:
            self.scheduler.remove_job(self._job_id(subscription_id))
        except Exception:
            pass

    async def _run_subscription(self, subscription_id: int) -> None:
        try:
            briefing = await self.service.run_new(subscription_id)
            if briefing is None:
                logger.warning("Subscription %s disappeared before its scheduled run", subscription_id)
            elif briefing.status != "completed":
                logger.warning("Scheduled briefing %s ended with %s", briefing.id, briefing.status)
        except Exception:
            logger.exception("Scheduled brief generation failed for subscription %s", subscription_id)

    @staticmethod
    def _job_id(subscription_id: int) -> str:
        return f"briefing-subscription-{subscription_id}"
