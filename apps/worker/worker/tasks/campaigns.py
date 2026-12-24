"""campaigns.dispatch (the beat tick) and telephony.fake_event (FakeProvider playback).

The dispatcher is api code (`app.modules.campaigns.dispatcher`). Ticks may overlap on several
workers: claims use SKIP LOCKED and slot leases an advisory lock, so that is safe. The provider
comes from TELEPHONY_PROVIDER (Plivo, or FakeProvider locally, whose accepted dials schedule
their scripted provider events here).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from redis.asyncio import Redis

from app.core.settings import ApiSettings
from app.database import models as _models  # noqa: F401  (every table, so foreign keys resolve)
from app.database.session import create_engine, create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.calls.models import Call
from app.modules.campaigns.dispatcher import Deps, dispatch_once, handle_provider_event
from app.modules.compliance.dnd import FailClosedDnd
from app.modules.telephony.base import DialRequest, TelephonyProvider
from app.modules.telephony.factory import create_provider
from app.modules.telephony.fake import script_for
from worker.celery_app import celery_app

log = logging.getLogger(__name__)
FAKE_EVENT = "telephony.fake_event"


def schedule_fake_events(settings: ApiSettings, request: DialRequest) -> None:
    celery_app.send_task(
        FAKE_EVENT,
        args=[str(request.organization_id), str(request.call_id), 0],
        countdown=settings.fake_call_step_s,
    )


def provider_for(settings: ApiSettings) -> TelephonyProvider:
    return create_provider(settings, on_fake_dial=lambda req: schedule_fake_events(settings, req))


async def run_dispatch(settings: ApiSettings) -> dict[str, int]:
    engine = create_engine(settings, pooled=False)
    redis = Redis.from_url(settings.redis_url)
    provider = provider_for(settings)
    try:
        stats = await dispatch_once(
            Deps(
                sessionmaker=create_sessionmaker(engine),
                redis=redis,
                settings=settings,
                provider=provider,
                dnd=FailClosedDnd(),
            )
        )
    finally:
        await close_provider(provider)
        await redis.aclose()
        await engine.dispose()
    return {
        "campaigns": stats.campaigns,
        "claimed": stats.claimed,
        "dialled": stats.dialled,
        "blocked": stats.blocked,
        "deferred": stats.deferred,
        "failed": stats.failed,
        "finished": len(stats.finished),
    }


@celery_app.task(name="campaigns.dispatch", acks_late=True, soft_time_limit=60, time_limit=90)
def dispatch() -> dict[str, int]:
    result = asyncio.run(run_dispatch(ApiSettings()))
    if result["claimed"] or result["finished"]:
        log.info("dispatch pass", extra=result)
    return result


async def run_fake_event(
    settings: ApiSettings, organization_id: str, call_id: str, step: int
) -> bool:
    """Apply step `step` of the call's script. Returns True if another step follows."""
    engine = create_engine(settings, pooled=False)
    try:
        async with create_sessionmaker(engine)() as s:
            await set_tenant(s, org_id=uuid.UUID(organization_id))
            call = await s.get(Call, uuid.UUID(call_id))
            if call is None:
                return False
            # A person erased during the call has no number any more; the call still has to end.
            script = script_for(call.to_e164 or "")
            if step >= len(script):
                return False
            event = script[step]
            await handle_provider_event(
                s,
                call.id,
                event.status,
                settings,
                hangup_cause=event.hangup_cause,
                occurred_at=datetime.now(UTC),
            )
            await s.commit()
            return step + 1 < len(script)
    finally:
        await engine.dispose()


@celery_app.task(name=FAKE_EVENT, acks_late=True, soft_time_limit=30, time_limit=45)
def fake_event(organization_id: str, call_id: str, step: int | str) -> None:
    step = int(step)  # the api enqueues string arguments
    settings = ApiSettings()
    if asyncio.run(run_fake_event(settings, organization_id, call_id, step)):
        celery_app.send_task(
            FAKE_EVENT,
            args=[organization_id, call_id, step + 1],
            countdown=settings.fake_call_step_s,
        )


async def close_provider(provider: object) -> None:
    inner = getattr(provider, "inner", provider)
    aclose = getattr(inner, "aclose", None)
    if aclose is not None:
        await aclose()
