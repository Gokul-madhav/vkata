"""Reconciliation (docs/telephony.md section 5, ADR 0002 #9). Celery beat, every 60 s.

Finds dialled calls with no provider news for RECONCILE_AFTER_S and asks the provider:

- provider call id, provider says *ended*: apply the real outcome (and billing) through the
  state machine;
- an `in_progress` call younger than its longest possible length whose voice session has not
  reported an end: healthy, the provider is not asked;
- provider call id, *live*: extend the slot lease; hang up an answered call whose stream never
  started (failed, not retried) or a call far past its time limit;
- provider call id, *unknown*, after RECONCILE_LOST_AFTER_S: failed, not retried;
- no provider call id (no callback yet): wait; after RECONCILE_LOST_AFTER_S: failed, **not
  retried**.

"Not retried" because a call whose dial outcome we never learned may have rung the person; a
new attempt could ring them twice. Calls are found through the global `call_slots` table (ids
only), then handled per org under tenant context, like the dispatcher (no RLS bypass).
"""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.agents.models import AgentVersion
from app.modules.billing.service import talk_limit_s
from app.modules.calls.models import Call
from app.modules.calls.state import TERMINAL
from app.modules.campaigns.dispatcher import handle_provider_event
from app.modules.campaigns.models import CallSlot
from app.modules.telephony.base import ProviderCallStatus, ProviderError, TelephonyProvider
from app.modules.telephony.processing import end_time

log = logging.getLogger(__name__)


@dataclass
class ReconcileStats:
    checked: int = 0
    settled: int = 0  # moved to a terminal state
    extended: int = 0
    hung_up: int = 0
    lost: int = 0
    errors: int = 0


async def reconcile_once(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: ApiSettings,
    provider: TelephonyProvider,
    now: datetime | None = None,
) -> ReconcileStats:
    at = now or datetime.now(UTC)
    stats = ReconcileStats()
    async with sessionmaker() as s:
        rows = (
            await s.execute(
                select(CallSlot.call_id, CallSlot.organization_id).where(
                    CallSlot.provider == provider.name,
                    CallSlot.acquired_at < at - timedelta(seconds=settings.reconcile_after_s),
                )
            )
        ).all()
    by_org: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for call_id, org_id in rows:
        by_org[org_id].append(call_id)
    for org_id, call_ids in by_org.items():
        for call_id in call_ids:
            stats.checked += 1
            try:
                await _reconcile_call(sessionmaker, settings, provider, org_id, call_id, at, stats)
            except ProviderError as e:
                stats.errors += 1
                log.warning("reconcile: provider lookup failed", extra={"error": str(e)[:200]})
            except Exception:
                stats.errors += 1
                log.exception("reconcile failed for a call", extra={"call_id": str(call_id)})
    return stats


async def _reconcile_call(  # noqa: PLR0911, PLR0912, PLR0915, PLR0917  (one branch per case above)
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: ApiSettings,
    provider: TelephonyProvider,
    org_id: uuid.UUID,
    call_id: uuid.UUID,
    now: datetime,
    stats: ReconcileStats,
) -> None:
    async with sessionmaker() as s:
        await set_tenant(s, org_id=org_id)
        call = (
            await s.execute(
                select(Call).where(Call.id == call_id).with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()
        if call is None:
            # Locked by a webhook right now (next pass), or gone.
            if await s.get(Call, call_id) is None:
                await s.execute(delete(CallSlot).where(CallSlot.call_id == call_id))
                await s.commit()
            return
        if call.status in TERMINAL:  # ended, but the slot leaked
            await s.execute(delete(CallSlot).where(CallSlot.call_id == call_id))
            await s.commit()
            return
        if call.status in ("queued", "validating"):
            return  # the dispatcher's business
        last = call.last_provider_event_at or call.dispatched_at or now
        quiet = now - last
        if (
            quiet < timedelta(seconds=settings.reconcile_after_s)
            and not _no_stream(call, settings, now)
        ) or await _healthy(s, settings, call, now):
            await _extend(s, settings, call.id, now)
            await s.commit()
            return
        lost = quiet >= timedelta(seconds=settings.reconcile_lost_after_s)
        if call.provider_call_id is None:
            if lost:
                await _fail_lost(s, settings, call, now, "no callback from the provider")
                stats.lost += 1
            await s.commit()
            return
        provider_call_id = call.provider_call_id
        await s.commit()  # don't hold the row lock across the provider request

    status = await provider.get_call(provider_call_id)

    async with sessionmaker() as s:
        await set_tenant(s, org_id=org_id)
        call = await s.get(Call, call_id, with_for_update=True)
        if call is None or call.status in TERMINAL:
            return
        if status.state == "ended" and status.target_status:
            at = end_time(call, status.ended_at, now)
            await handle_provider_event(
                s,
                call.id,
                status.target_status,
                settings,
                hangup_cause=status.hangup_cause,
                occurred_at=at,
                source="reconciler",
                reason="provider reports the call ended",
            )
            if at == now:
                # The provider gave no usable end time: how long ago it ended is not known, and
                # the time until we looked is not talk time (its own duration, if any, counts).
                call.duration_s = None
            _apply_details(call, status)
            stats.settled += 1
        elif status.state == "live":
            await _extend(s, settings, call.id, now)
            stats.extended += 1
            hang_up, why = await _should_hang_up(s, settings, call, now)
            if hang_up:
                if call.status == "answered":
                    call.error = {
                        "message": why,
                        "no_retry": True,
                        "no_charge": why == NO_STREAM,
                    }
                    await handle_provider_event(
                        s,
                        call.id,
                        "failed",
                        settings,
                        occurred_at=now,
                        source="reconciler",
                        reason=why,
                    )
                await s.commit()
                await provider.hangup(provider_call_id)
                stats.hung_up += 1
                return
        elif lost:
            await _fail_lost(s, settings, call, now, "provider has no record of the call")
            stats.lost += 1
        await s.commit()


NO_STREAM = "voice stream never started"


def _no_stream(call: Call, settings: ApiSettings, now: datetime) -> bool:
    return (
        call.status == "answered"
        and call.answered_at is not None
        and now - call.answered_at > timedelta(seconds=settings.reconcile_no_stream_s)
    )


async def _max_talk_s(s: AsyncSession, call: Call) -> int:
    version = await s.get(AgentVersion, call.agent_version_id)
    return int((version.config if version else {}).get("max_call_duration_s") or 300)


async def _healthy(s: AsyncSession, settings: ApiSettings, call: Call, now: datetime) -> bool:
    """A conversation that is simply going on: no news is normal, so Plivo's API (rate limited)
    is not asked about it. Once the agent reported the end, or the call is older than it can
    be, a missing hangup callback is looked up as before."""
    if call.status != "in_progress" or call.answered_at is None or call.end_reason is not None:
        return False
    longest = talk_limit_s(call, await _max_talk_s(s, call)) + settings.call_time_limit_buffer_s
    return now - call.answered_at < timedelta(seconds=longest)


async def _should_hang_up(
    s: AsyncSession, settings: ApiSettings, call: Call, now: datetime
) -> tuple[bool, str]:
    if _no_stream(call, settings, now):
        return True, NO_STREAM
    if call.answered_at is not None:
        limit = await _max_talk_s(s, call) + settings.call_time_limit_buffer_s + 300
        if now - call.answered_at > timedelta(seconds=limit):
            return True, "call ran past its time limit"
    return False, ""


def _apply_details(call: Call, status: ProviderCallStatus) -> None:
    if status.billed_duration_s is not None:
        call.billed_duration_s = status.billed_duration_s
    if status.cost is not None:
        call.cost_amount = status.cost
    if status.duration_s is not None and (status.answered or call.answered_at is not None):
        call.duration_s = status.duration_s
    if status.hangup_source:
        call.hangup_source = status.hangup_source[:30]


async def _extend(
    s: AsyncSession, settings: ApiSettings, call_id: uuid.UUID, now: datetime
) -> None:
    await s.execute(
        update(CallSlot)
        .where(CallSlot.call_id == call_id)
        .values(expires_at=now + timedelta(seconds=settings.call_slot_lease_s))
    )


async def _fail_lost(
    s: AsyncSession, settings: ApiSettings, call: Call, now: datetime, why: str
) -> None:
    call.error = {**(call.error or {}), "message": why, "no_retry": True, "no_charge": True}
    await handle_provider_event(
        s, call.id, "failed", settings, occurred_at=now, source="reconciler", reason=why
    )
    # Nobody knows when it really ended: the time until we gave up is not talk time, and must
    # not be charged as credits.
    call.duration_s = None
