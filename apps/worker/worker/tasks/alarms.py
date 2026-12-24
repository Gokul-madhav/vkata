"""alarms.check (beat, every five minutes): email the platform admins when calls start
failing, and when they work again. The logic is api code (app/modules/platform_admin/alarms.py)."""

from __future__ import annotations

import asyncio
import logging

from redis.asyncio import Redis

from app.common.email import create_email_sender
from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.modules.platform_admin.alarms import check_alarms
from worker.celery_app import celery_app
from worker.tasks.telephony import database

log = logging.getLogger(__name__)


async def run_check(settings: ApiSettings) -> list[str]:
    async with database(settings) as sm, Redis.from_url(settings.redis_url) as redis:
        return await check_alarms(sm, redis, create_email_sender(settings), settings)


@celery_app.task(name="alarms.check", acks_late=True, soft_time_limit=75, time_limit=85)
def check_task() -> list[str]:
    sent = asyncio.run(run_check(ApiSettings()))
    if sent:
        log.warning("alarm emails sent", extra={"about": ", ".join(sent)})
    return sent
