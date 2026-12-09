"""Daily usage rebuild (Phase 9). The logic is api code (app/modules/billing/service.py).

usage.aggregate (beat, every 10 minutes): for every organization, rebuild usage_daily for
yesterday and today (UTC) from calls and usage_records. Rebuilding replaces the rows, so a
late provider callback (billed duration, cost) is picked up on the next run. Older days can be
rebuilt with `python scripts/rebuild_usage.py` or "Refresh now" on the Billing page.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.tenant import set_tenant
from app.modules.billing.service import aggregate_daily
from app.modules.organizations.models import Organization
from worker.celery_app import celery_app
from worker.tasks.telephony import database

log = logging.getLogger(__name__)


async def run_aggregate(settings: ApiSettings, days: int = 2) -> int:
    today = datetime.now(UTC).date()
    first = today - timedelta(days=days - 1)
    rows = 0
    async with database(settings) as sm:
        async with sm() as s:
            orgs = list((await s.execute(select(Organization.id))).scalars())
        for org_id in orgs:
            try:
                async with sm() as s:
                    await set_tenant(s, org_id=org_id)
                    rows += await aggregate_daily(s, org_id, first, today)
                    await s.commit()
            except Exception:
                log.exception("usage aggregation failed", extra={"organization_id": str(org_id)})
    return rows


@celery_app.task(name="usage.aggregate", acks_late=True, soft_time_limit=300, time_limit=360)
def aggregate_task() -> int:
    return asyncio.run(run_aggregate(ApiSettings()))
