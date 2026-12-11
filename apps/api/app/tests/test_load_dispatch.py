"""Dispatcher load check (reliability audit 2026-12-11, section 6). Opt-in, slow:

    docker compose --profile tools run --rm -e VKATA_LOAD_TEST=1 tools \
        pytest -q -s apps/api/app/tests/test_load_dispatch.py

Real Postgres and Redis, FakeProvider (no phone calls). Several dispatchers run in parallel
against many queued calls while a "network" task ends in-flight calls through the real provider
event path. It checks the limits and duplicate protection under load, and prints throughput,
latency of a dispatcher pass and the peak number of Postgres connections. It says nothing
about Plivo, Sarvam or the voice-engine under load.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from collections.abc import Callable
from datetime import datetime, timedelta

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.calls.models import Call
from app.modules.campaigns.dispatcher import Deps, dispatch_once, handle_provider_event
from app.modules.compliance.dnd import StaticDnd
from app.modules.telephony.fake import FakeProvider
from app.tests.conftest import Factory
from app.tests.phase4 import calling_hours, contact, mobile, ready_org, started

pytestmark = [
    pytest.mark.usefixtures("clean"),
    pytest.mark.skipif(os.environ.get("VKATA_LOAD_TEST") != "1", reason="opt-in load test"),
]

CALLS = 300
DISPATCHERS = 4
LIMIT = 25  # provider, org and campaign concurrency
CPS = 10


async def test_dispatcher_under_load(  # noqa: PLR0915  (one scenario, measured end to end)
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    for i in range(CALLS):
        await contact(client, org, mobile(i))
    await started(client, org, max_concurrent=LIMIT)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE organizations SET max_concurrent_calls = :n WHERE id = :o"),
            {"n": LIMIT, "o": org.id},
        )
        saved = (
            await conn.execute(
                text("SELECT code, max_concurrent_calls, minutes_per_month FROM plans")
            )
        ).all()
        await conn.execute(
            text("UPDATE plans SET max_concurrent_calls = :n, minutes_per_month = 1000000"),
            {"n": LIMIT},
        )
    s = settings.model_copy(
        update={
            "provider_cps": CPS,
            "provider_max_concurrent": LIMIT,
            "org_default_max_concurrent": LIMIT,
        }
    )
    base, start = calling_hours(), time.monotonic()

    def clock() -> datetime:  # inside calling hours, advancing in real time (CPS buckets)
        return base + timedelta(seconds=time.monotonic() - start)

    provider = FakeProvider()
    sm = create_sessionmaker(app_engine)
    redis = Redis.from_url(s.redis_url)
    done = asyncio.Event()
    pass_ms: list[float] = []
    peak_slots = peak_conns = 0

    async def dispatcher() -> None:
        while not done.is_set():
            t = time.monotonic()
            await dispatch_once(_deps(sm, redis, s, provider, clock))
            pass_ms.append((time.monotonic() - t) * 1000)
            await asyncio.sleep(0.2)

    async def network() -> None:
        """Ends dialled calls a little later, like Plivo's hangup callback."""
        ended: set[object] = set()
        while not done.is_set():
            for req in list(provider.dialled):
                if req.call_id in ended:
                    continue
                ended.add(req.call_id)
                async with sm() as ses:
                    await set_tenant(ses, org_id=org.id)
                    await handle_provider_event(ses, req.call_id, "completed", s)
                    await ses.commit()
            await asyncio.sleep(0.5)

    async def monitor() -> None:
        nonlocal peak_slots, peak_conns
        while not done.is_set():
            async with engine.connect() as conn:
                slots = (
                    await conn.execute(
                        text("SELECT count(*) FROM call_slots WHERE expires_at >= :n"),
                        {"n": clock()},
                    )
                ).scalar_one()
                conns = (
                    await conn.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity"
                            " WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            peak_slots, peak_conns = max(peak_slots, slots), max(peak_conns, conns)
            ended = await _count(engine, "SELECT count(*) FROM calls WHERE status = 'completed'")
            if ended >= CALLS:
                done.set()
            await asyncio.sleep(0.1)

    try:
        await asyncio.wait_for(
            asyncio.gather(*[dispatcher() for _ in range(DISPATCHERS)], network(), monitor()),
            timeout=600,
        )
    finally:
        done.set()
        await redis.aclose()
        async with engine.begin() as conn:
            for code, conc, minutes in saved:
                await conn.execute(
                    text(
                        "UPDATE plans SET max_concurrent_calls = :c, minutes_per_month = :m "
                        "WHERE code = :k"
                    ),
                    {"c": conc, "m": minutes, "k": code},
                )
    elapsed = time.monotonic() - start
    dialled = [r.call_id for r in provider.dialled]
    per_second: dict[int, int] = {}
    async with sm() as ses:
        await set_tenant(ses, org_id=org.id)
        for call_id in dialled:
            call = await ses.get(Call, call_id)
            assert call is not None and call.dispatched_at is not None
            sec = int(call.dispatched_at.timestamp())
            per_second[sec] = per_second.get(sec, 0) + 1
    print(
        f"\nload: {CALLS} calls, {DISPATCHERS} dispatchers, limit {LIMIT}, cps {CPS}\n"
        f"  wall time {elapsed:.1f} s, {len(dialled) / elapsed:.1f} dials/s\n"
        f"  dispatcher pass p50 {statistics.median(pass_ms):.0f} ms, "
        f"p95 {sorted(pass_ms)[int(0.95 * (len(pass_ms) - 1))]:.0f} ms, passes {len(pass_ms)}\n"
        f"  peak live slots {peak_slots} (limit {LIMIT}), peak dials in one second "
        f"{max(per_second.values())} (cps {CPS})\n"
        f"  peak Postgres connections {peak_conns}"
    )
    assert len(dialled) == CALLS
    assert len(set(dialled)) == CALLS  # nobody dialled twice
    assert peak_slots <= LIMIT
    assert max(per_second.values()) <= CPS
    assert await _count(engine, "SELECT count(*) FROM call_slots") == 0  # nothing leaked


def _deps(
    sm: async_sessionmaker[AsyncSession],
    redis: Redis,
    s: ApiSettings,
    provider: FakeProvider,
    clock: Callable[[], datetime],
) -> Deps:
    return Deps(
        sessionmaker=sm,
        redis=redis,
        settings=s,
        provider=provider,
        dnd=StaticDnd("clear"),
        now=clock,
    )


async def _count(engine: AsyncEngine, sql: str) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text(sql))).scalar_one())
