"""Outbound deliveries (Phase 9). The logic is api code (app/modules/integrations/delivery.py).

- deliveries.sweep: beat, every few seconds: claim due rows from delivery_queue (leased, so a
  dead worker's claim expires) and enqueue one deliveries.deliver per delivery.
- deliveries.deliver: send one webhook or integration call inside the delivery's tenant;
  retries are scheduled by the delivery itself (backoff in delivery_queue.due_at).
"""

from __future__ import annotations

import asyncio
import logging
import uuid

import httpx
from redis.asyncio import Redis

from app.common.tasks import SLOW_QUEUE
from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.tenant import set_tenant
from app.modules.integrations.delivery import LEASE_S, claim, deliver
from worker.celery_app import celery_app
from worker.tasks.telephony import database

log = logging.getLogger(__name__)


# With this many jobs waiting for the slow worker, new ones only make its line longer.
MAX_WAITING = 50


async def run_sweep(settings: ApiSettings) -> int:
    async with Redis.from_url(settings.redis_url) as redis:
        waiting = int(await redis.llen(SLOW_QUEUE))
    if waiting >= MAX_WAITING:
        log.warning("the slow worker is behind; deliveries wait", extra={"waiting": waiting})
        return 0
    async with database(settings) as sm:
        claimed = await claim(sm)
    for org_id, delivery_id in claimed:
        celery_app.send_task(
            "deliveries.deliver", args=[str(org_id), str(delivery_id)], expires=LEASE_S
        )  # an older copy is dropped: the sweep has sent a new one by then
    return len(claimed)


@celery_app.task(name="deliveries.sweep", acks_late=True, soft_time_limit=20, time_limit=30)
def sweep_task() -> int:
    return asyncio.run(run_sweep(ApiSettings()))


async def run_deliver(
    settings: ApiSettings,
    organization_id: str,
    delivery_id: str,
    http: httpx.AsyncClient | None = None,
) -> str:
    client = http or httpx.AsyncClient(timeout=settings.webhook_timeout_s, follow_redirects=False)
    try:
        async with database(settings) as sm, sm() as s:
            await set_tenant(s, org_id=uuid.UUID(organization_id))
            return await deliver(s, settings, client, uuid.UUID(delivery_id))
    finally:
        if http is None:
            await client.aclose()


@celery_app.task(name="deliveries.deliver", acks_late=True, soft_time_limit=60, time_limit=90)
def deliver_task(organization_id: str, delivery_id: str) -> str:
    return asyncio.run(run_deliver(ApiSettings(), organization_id, delivery_id))
