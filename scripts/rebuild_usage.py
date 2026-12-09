"""Rebuild the daily usage totals (usage_daily) for a range of days, for every organization.

The worker rebuilds yesterday and today every 10 minutes. Use this after a backfill or to
rebuild older days. It is safe to re-run: each run replaces the range.

    docker compose cp scripts/rebuild_usage.py worker:/tmp/rebuild_usage.py
    docker compose exec worker python /tmp/rebuild_usage.py 2026-11-01 2026-12-02
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date

from sqlalchemy import select

from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.session import create_engine, create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.billing.service import aggregate_daily
from app.modules.organizations.models import Organization


async def main(first: date, last: date) -> None:
    engine = create_engine(ApiSettings(), pooled=False)
    sm = create_sessionmaker(engine)
    try:
        async with sm() as s:
            orgs = list((await s.execute(select(Organization.id))).scalars())
        total = 0
        for org_id in orgs:
            async with sm() as s:
                await set_tenant(s, org_id=org_id)
                total += await aggregate_daily(s, org_id, first, last)
                await s.commit()
        print(f"{len(orgs)} organizations, {total} daily rows, {first} to {last}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    asyncio.run(main(date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])))
