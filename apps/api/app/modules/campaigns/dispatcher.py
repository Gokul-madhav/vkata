"""The dispatcher (call-lifecycle.md section 4, ADR 0007), run by Celery beat every few seconds.

One pass:
1. Reclaim expired concurrency slots; read the global `dispatch_registry` (ids only).
2. Per campaign, inside that org's tenant context (RLS applies; no role bypasses it):
   - flip `scheduled` to `running` at start_at; finish `stopping`/`running` campaigns that are
     idle; skip paused ones;
   - claim due queued calls with `FOR UPDATE SKIP LOCKED` (parallel dispatchers never take the
     same call) and move them to `validating`, which is the claim;
   - per call, in its own transaction: re-read the campaign, re-run the compliance gate,
     take a CPS token (Redis, fails closed), lease a concurrency slot (database, serialised
     per provider with an advisory lock, checked against provider, org and campaign limits),
     then `initiating` and commit;
   - dial through the provider outside any transaction and store the provider call id.
3. Provider events (Plivo webhooks, FakeProvider playback, the reconciler) go through
   `handle_provider_event`, which releases the slot and applies the retry policy.

A dial whose outcome is unknown (timeout after the request was sent) stays `initiating`: it is
never dialled again; callbacks or the reconciler settle it (ADR 0002 #8).

The database is the source of truth for concurrency (call_slots); Redis only meters CPS.
"""

from __future__ import annotations

import dataclasses
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import ColumnElement, delete, exists, func, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.agents.models import AgentVersion
from app.modules.billing import service as billing
from app.modules.calls.models import IN_FLIGHT_STATUSES, Call
from app.modules.calls.service import MAX_LEAD_CALLS_PER_DAY, lead_calls_today
from app.modules.calls.state import TERMINAL, Outcome, Source, apply_transition
from app.modules.campaigns import checks
from app.modules.campaigns.live import mark_changed
from app.modules.campaigns.models import CallSlot, Campaign, CampaignContact, DispatchRegistry
from app.modules.campaigns.service import finish_if_idle
from app.modules.compliance.dnd import DndChecker
from app.modules.compliance.gate import Reason
from app.modules.contacts.models import Contact
from app.modules.organizations.models import Organization
from app.modules.platform_admin.alarms import note_problem, problem_in
from app.modules.telephony.base import DialRequest, ProviderError, TelephonyProvider

log = logging.getLogger(__name__)
STALE_VALIDATING = timedelta(minutes=5)
BUSY_NUMBER_RETRY = timedelta(minutes=5)
# Set when a call ended because the voice vendor's account is empty: the agent can't speak, so
# nobody else is rung until it expires. Then calls start again; if the account is still empty,
# the first one that ends sets it again.
VOICE_DOWN_KEY = "dispatch:voice_down"
VOICE_DOWN_PAUSE = timedelta(minutes=5)
OUTSIDE_WINDOW = "outside calling window"  # reason on the call's history
DIAL_ERROR_RETRY = timedelta(minutes=1)


@dataclass
class Deps:
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis
    settings: ApiSettings
    provider: TelephonyProvider
    dnd: DndChecker
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    # Calls of this pass whose dial the provider refused for now (rate limit, outage).
    refused_for_now: set[uuid.UUID] = field(default_factory=set)


@dataclass
class Stats:
    campaigns: int = 0
    claimed: int = 0
    dialled: int = 0
    blocked: int = 0
    deferred: int = 0  # back to the queue: window, capacity, CPS, busy number
    failed: int = 0
    plan_blocked: int = 0  # campaigns skipped: plan minutes used up or subscription cancelled
    finished: list[uuid.UUID] = field(default_factory=list)


# ---------- the pass ----------


async def pause_for_voice_outage(redis: Redis) -> None:
    log.error("voice vendor has no credits left: automatic calls are paused")
    try:
        await redis.set(VOICE_DOWN_KEY, "1", ex=VOICE_DOWN_PAUSE)
    except RedisError:
        log.warning("could not store the voice outage")


async def _voice_is_down(redis: Redis) -> bool:
    try:
        return bool(await redis.exists(VOICE_DOWN_KEY))
    except RedisError:
        return False  # the CPS limiter fails closed without Redis, so nothing is dialled anyway


async def dispatch_once(deps: Deps) -> Stats:
    stats = Stats()
    if await _voice_is_down(deps.redis):
        return stats
    async with deps.sessionmaker() as s:
        # Expired slots are not deleted here: they no longer count for capacity
        # (acquire_slot, free_capacity), and the reconciler settles their calls and removes
        # them. Deleting them hid calls whose lease ran out from every safety net.
        registry = (
            await s.execute(
                select(DispatchRegistry.campaign_id, DispatchRegistry.organization_id).order_by(
                    DispatchRegistry.updated_at
                )
            )
        ).all()
        await s.commit()
    for campaign_id, org_id in registry:
        stats.campaigns += 1
        try:
            await _dispatch_campaign(deps, org_id, campaign_id, stats)
        except Exception:
            log.exception("dispatch failed for campaign", extra={"campaign_id": str(campaign_id)})
    return stats


async def _dispatch_campaign(
    deps: Deps, org_id: uuid.UUID, campaign_id: uuid.UUID, stats: Stats
) -> None:
    now = deps.now()
    async with deps.sessionmaker() as s:
        await set_tenant(s, org_id=org_id)
        c = await s.get(Campaign, campaign_id)
        if c is None or c.deleted_at is not None:
            await s.execute(
                delete(DispatchRegistry).where(DispatchRegistry.campaign_id == campaign_id)
            )
            await s.commit()
            return
        if c.status == "scheduled" and c.start_at is not None and c.start_at <= now:
            c.status, c.updated_at = "running", now
        await _recover_stale(s, c, now)
        if c.status in ("stopping", "running") and await finish_if_idle(s, c, now):
            stats.finished.append(c.id)
            await s.commit()
            return
        if c.status != "running":
            await s.commit()
            return
        # Phase 9: no minutes left (or a cancelled subscription): the calls wait in the queue.
        if await billing.dial_block_reason(s, org_id, now) is not None:
            stats.plan_blocked += 1
            await s.commit()
            return
        budget = await free_capacity(s, deps.settings, c, now)
        if budget <= 0:
            await s.commit()
            return
        claimed = await _claim(s, c, min(budget, deps.settings.dispatch_batch), now, stats)
        await s.commit()
    stats.claimed += len(claimed)
    for call_id in claimed:
        keep_going = await _process_call(deps, org_id, call_id, stats)
        if not keep_going:
            break
    # Anything claimed but not processed (stopped early) goes back to the queue.
    async with deps.sessionmaker() as s:
        await set_tenant(s, org_id=org_id)
        for call_id in claimed:
            row = await s.get(Call, call_id)
            if row is not None and row.status == "validating":
                await _requeue(s, row, deps.now(), "capacity reached")
        await s.commit()


def number_on_a_call() -> ColumnElement[bool]:
    """A number that is on a call right now (another campaign, an incoming call) waits. Left
    out of the claim: claiming it would break the one-call-per-number index, and that error
    would stop the whole campaign until the other call ends."""
    other = aliased(Call)
    return exists().where(
        other.organization_id == Call.organization_id,
        other.to_e164 == Call.to_e164,
        other.status.in_(IN_FLIGHT_STATUSES),
    )


def just_rung(now: datetime) -> ColumnElement[bool]:
    """Nor is someone rung again within minutes of a call (answered or not)."""
    last = aliased(Call)
    return exists().where(
        last.organization_id == Call.organization_id,
        last.to_e164 == Call.to_e164,
        last.status.in_(("completed", "no_answer", "busy")),
        last.updated_at > func.now() - BUSY_NUMBER_RETRY,  # bounds the search (index)
        last.ended_at > now - BUSY_NUMBER_RETRY,
    )


async def _claim(
    s: AsyncSession, c: Campaign, limit: int, now: datetime, stats: Stats
) -> list[uuid.UUID]:
    """Take up to `limit` due calls of this campaign (queued -> validating)."""
    rows = (
        await s.execute(
            select(Call)
            .join(CampaignContact, CampaignContact.id == Call.campaign_contact_id)
            .where(
                Call.campaign_id == c.id,
                Call.status == "queued",
                CampaignContact.status == "queued",
                CampaignContact.next_attempt_at <= now,
                ~number_on_a_call(),
                ~just_rung(now),
            )
            .order_by(CampaignContact.next_attempt_at, Call.id)
            .limit(limit)
            .with_for_update(of=Call, skip_locked=True)
        )
    ).scalars()
    claimed: list[uuid.UUID] = []
    for call_id in [call.id for call in rows]:
        try:
            async with s.begin_nested():
                await apply_transition(
                    s,
                    call_id,
                    "validating",
                    source="dispatcher",
                    reason="claimed",
                    occurred_at=now,
                )
        except IntegrityError:  # its number got into a call this very moment: next tick
            stats.deferred += 1
            continue
        claimed.append(call_id)
    if claimed:
        # To the back of the line: when all lines are busy, the next pass starts with the
        # other campaigns, so one long campaign can't keep every business waiting.
        await s.execute(
            update(DispatchRegistry)
            .where(DispatchRegistry.campaign_id == c.id)
            .values(updated_at=now)
        )
        mark_changed(s, c.id)  # the live view: publish after this commit too
    return claimed


async def _process_call(  # noqa: PLR0911, PLR0912, PLR0915  (one decision chain per call)
    deps: Deps, org_id: uuid.UUID, call_id: uuid.UUID, stats: Stats
) -> bool:
    """Gate, CPS, slot, initiate, dial. Returns False when this campaign's pass should stop
    (no capacity or CPS left)."""
    now = deps.now()
    async with deps.sessionmaker() as s:
        await set_tenant(s, org_id=org_id)
        call = (
            await s.execute(select(Call).where(Call.id == call_id).with_for_update())
        ).scalar_one_or_none()
        if call is None or call.status != "validating":
            return True
        c = await s.get(Campaign, call.campaign_id) if call.campaign_id else None
        if c is None or c.status != "running":
            if c is not None and c.status in ("stopping", "stopped"):
                await apply_transition(s, call, "cancelled", source="dispatcher", reason="stopped")
                await _close_job(s, call, "cancelled")
            else:
                await _requeue(s, call, now, "campaign not running")
            await s.commit()
            return False
        contact = await s.get(Contact, call.contact_id) if call.contact_id else None
        inputs = await checks.load_inputs(s, c, deps.settings)
        if contact is None:
            reasons = [Reason.contact_not_active]
            view = None
        else:
            view = (await checks.gate_contacts(s, org_id, [contact], c, deps.dnd))[contact.id]
            reasons = list(inputs.check(view, now).reasons)
        if reasons:
            if view is not None and set(reasons) <= checks.TIME_REASONS:
                when = checks.next_allowed_at(inputs, view, now)
                if when is not None:
                    await _requeue(s, call, when, OUTSIDE_WINDOW)
                    stats.deferred += 1
                    await s.commit()
                    return True
            await _block(s, call, [r.value for r in reasons])
            stats.blocked += 1
            await s.commit()
            return True
        busy = await s.scalar(
            select(func.count())
            .select_from(Call)
            .where(
                Call.organization_id == org_id,
                Call.to_e164 == call.to_e164,
                Call.id != call.id,
                Call.status.in_(IN_FLIGHT_STATUSES),
            )
        )
        if busy:
            await _requeue(s, call, now + BUSY_NUMBER_RETRY, "number already on a call")
            stats.deferred += 1
            await s.commit()
            return True
        if not await take_cps(deps.redis, deps.provider.name, deps.settings.provider_cps, now):
            await _requeue(s, call, now, "CPS limit")
            stats.deferred += 1
            await s.commit()
            return False
        if not await acquire_slot(
            s, deps.settings, call=call, c=c, provider=deps.provider.name, now=now
        ):
            await _requeue(s, call, now, "concurrency limit")
            stats.deferred += 1
            await s.commit()
            return False
        await apply_transition(
            s, call, "initiating", source="dispatcher", reason="gate passed", occurred_at=now
        )
        job = await s.get(CampaignContact, call.campaign_contact_id, with_for_update=True)
        if job is not None:
            job.status, job.attempts, job.updated_at = "active", call.attempt_no, now
        request = await dial_request(s, deps.settings, call)
        if c.kind == "instant":
            # A lead is only stored when the person ticked that they agree to be called, so any
            # number may be rung (dial guard only; the compliance gate above already passed).
            request = dataclasses.replace(request, approved_test_number=True)
        await s.commit()

    if await dial(deps, request):
        stats.dialled += 1
        return True
    stats.failed += 1
    # A provider that is rate limiting or unreachable will refuse the rest of the batch too:
    # stop this campaign's pass; the next tick tries again.
    return not request_refused_for_now(deps, request)


def _max_line_s(version: AgentVersion | None, settings: ApiSettings) -> int:
    max_s = int((version.config if version else {}).get("max_call_duration_s") or 300)
    return max_s + settings.call_time_limit_buffer_s


async def dial_request(s: AsyncSession, settings: ApiSettings, call: Call) -> DialRequest:
    """What the provider needs; the time limit is the agent's maximum call length plus a
    buffer, so the provider ends a call even if everything on our side is gone."""
    limit = _max_line_s(await s.get(AgentVersion, call.agent_version_id), settings)
    if call.reserved_s is not None:  # no longer than the credit held for it
        limit = min(limit, call.reserved_s)
    return DialRequest(
        call_id=call.id,
        organization_id=call.organization_id,
        to_e164=call.to_e164 or "",
        from_e164=call.from_e164 or "",
        idempotency_key=call.idempotency_key,
        time_limit_s=limit,
        ring_timeout_s=settings.ring_timeout_s,
    )


def request_refused_for_now(deps: Deps, request: DialRequest) -> bool:
    return request.call_id in deps.refused_for_now


async def dial(deps: Deps, request: DialRequest) -> bool:
    """Dial a call that is already `initiating` with a slot, outside any transaction.
    Returns True if the provider accepted it (or may have)."""
    org_id, call_id = request.organization_id, request.call_id
    try:
        result = await deps.provider.dial(request)
    except ProviderError as e:
        await note_problem(deps.redis, "plivo", problem_in(str(e)))
        async with deps.sessionmaker() as s:
            await set_tenant(s, org_id=org_id)
            row = await s.get(Call, call_id, with_for_update=True)
            if row is not None:
                row.error = {
                    "message": str(e)[:300],
                    "retryable": e.retryable,
                    "ambiguous": e.ambiguous,
                    # Never reached the person (rate limit, provider concurrency, unreachable):
                    # on_call_ended redials without using up an attempt.
                    "not_dialled": e.retryable and not e.ambiguous,
                }
                if e.retryable and not e.ambiguous:
                    deps.refused_for_now.add(call_id)
                if e.ambiguous:
                    log.warning("dial outcome unknown", extra={"call_id": str(call_id)})
                else:
                    await apply_transition(
                        s, row, "failed", source="dispatcher", reason="dial failed"
                    )
                    await on_call_ended(s, row, deps.settings, deps.now())
            await s.commit()
        return e.ambiguous
    async with deps.sessionmaker() as s:
        await set_tenant(s, org_id=org_id)
        row = await s.get(Call, call_id, with_for_update=True)
        if row is not None:
            row.provider_call_id = row.provider_call_id or result.provider_call_id
            row.provider_request_id = row.provider_request_id or result.provider_request_id
        await s.commit()
    return True


# ---------- capacity ----------


async def _org_limit(s: AsyncSession, settings: ApiSettings, org_id: uuid.UUID) -> int:
    """The org's concurrent-call limit: the plan's, capped by the operator override on the
    organization (or the deployment default)."""
    limit = await s.scalar(
        select(Organization.max_concurrent_calls).where(Organization.id == org_id)
    )
    cap = int(limit) if limit else settings.org_default_max_concurrent
    return min(cap, await billing.concurrency_limit(s, org_id))


async def free_capacity(s: AsyncSession, settings: ApiSettings, c: Campaign, now: datetime) -> int:
    """Rough upper bound for how many calls to claim; acquire_slot is the exact check."""
    row = (
        await s.execute(
            select(
                func.count().filter(CallSlot.provider == settings.telephony_provider),
                func.count().filter(CallSlot.organization_id == c.organization_id),
                func.count().filter(CallSlot.campaign_id == c.id),
            ).where(CallSlot.expires_at >= now)
        )
    ).one()
    provider_n, org_n, campaign_n = (int(x) for x in row)
    return min(
        settings.provider_max_concurrent - provider_n,
        await _org_limit(s, settings, c.organization_id) - org_n,
        c.max_concurrent - campaign_n,
    )


async def acquire_slot(
    s: AsyncSession,
    settings: ApiSettings,
    *,
    call: Call,
    c: Campaign | None,
    provider: str,
    now: datetime,
) -> bool:
    """Lease one slot if the provider account, the org and the campaign (if any; a test call
    has none) all have room.
    Serialised per provider with a transaction-scoped advisory lock, so parallel dispatchers
    can't both take the last slot; the lock is released when the caller commits."""
    await s.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"call_slots:{provider}"))))
    row = (
        await s.execute(
            select(
                func.count().filter(CallSlot.provider == provider),
                func.count().filter(CallSlot.organization_id == call.organization_id),
                func.count().filter(CallSlot.campaign_id == (c.id if c else None)),
            ).where(CallSlot.expires_at >= now)
        )
    ).one()
    provider_n, org_n, campaign_n = (int(x) for x in row)
    if (
        provider_n >= settings.provider_max_concurrent
        or org_n >= await _org_limit(s, settings, call.organization_id)
        or (c is not None and campaign_n >= c.max_concurrent)
    ):
        return False
    # Hold credit for it too, so calls running together can't go past what is left.
    version = await s.get(AgentVersion, call.agent_version_id)
    if not await billing.reserve_call(s, call, _max_line_s(version, settings), now):
        return False
    s.add(
        CallSlot(
            call_id=call.id,
            organization_id=call.organization_id,
            campaign_id=c.id if c else None,
            provider=provider,
            acquired_at=now,
            expires_at=now + timedelta(seconds=settings.call_slot_lease_s),
        )
    )
    await s.flush()
    return True


async def take_cps(redis: Redis, provider: str, cps: int, now: datetime) -> bool:
    """One call attempt per token; at most `cps` per wall-clock second per provider account.
    Fails closed: if Redis is unreachable nothing is dialled."""
    key = f"vkata:cps:{provider}:{int(now.timestamp())}"
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, 5)
            count, _ = await pipe.execute()
    except (RedisError, OSError):
        log.warning("CPS meter unavailable; not dialling", extra={"provider": provider})
        return False
    return int(count) <= cps


# ---------- job bookkeeping ----------


async def _requeue(s: AsyncSession, call: Call, when: datetime, reason: str) -> None:
    await apply_transition(s, call, "queued", source="dispatcher", reason=reason)
    job = await s.get(CampaignContact, call.campaign_contact_id, with_for_update=True)
    if job is not None:
        job.next_attempt_at, job.updated_at = when, datetime.now(UTC)


async def _block(s: AsyncSession, call: Call, reasons: list[str]) -> None:
    call.blocked_reasons = reasons
    await apply_transition(
        s, call, "blocked_compliance", source="dispatcher", reason=", ".join(reasons)
    )
    job = await s.get(CampaignContact, call.campaign_contact_id, with_for_update=True)
    if job is not None:
        job.status, job.blocked_reasons = "blocked", reasons
        job.last_outcome, job.next_attempt_at = "blocked_compliance", None


async def _close_job(s: AsyncSession, call: Call, status: str) -> None:
    job = await s.get(CampaignContact, call.campaign_contact_id, with_for_update=True)
    if job is not None:
        job.status, job.last_outcome, job.next_attempt_at = status, call.status, None


async def _recover_stale(s: AsyncSession, c: Campaign, now: datetime) -> None:
    """Calls a crashed dispatcher left in `validating` (no slot, nothing dialled) go back."""
    stale = (
        await s.execute(
            select(Call)
            .where(
                Call.campaign_id == c.id,
                Call.status == "validating",
                # Database time, like updated_at itself (not the injectable clock).
                Call.updated_at < func.now() - STALE_VALIDATING,
            )
            .with_for_update(skip_locked=True)
        )
    ).scalars()
    for call in stale:
        await apply_transition(s, call, "queued", source="reconciler", reason="stale claim")


async def on_call_ended(s: AsyncSession, call: Call, settings: ApiSettings, now: datetime) -> None:
    """A call reached a terminal state: free its slot, then retry or close the job (rule 3)."""
    await s.flush()  # the terminal status must be written before a retry call is inserted
    await s.execute(delete(CallSlot).where(CallSlot.call_id == call.id))
    if call.campaign_contact_id is None or call.campaign_id is None:
        return
    job = await s.get(CampaignContact, call.campaign_contact_id, with_for_update=True)
    c = await s.get(Campaign, call.campaign_id)
    if job is None or c is None:
        return
    job.last_outcome, job.updated_at = call.status, now
    if call.contact_id is not None and await _contact_deleted(s, call.contact_id):
        # Deleted while this call was live: nobody is rung again.
        job.status, job.next_attempt_at = "done", None
        await s.flush()
        await finish_if_idle(s, c, now)
        return
    error = call.error or {}
    if (
        call.status == "failed"
        and error.get("not_dialled")
        and c.status in ("running", "paused", "scheduled")
        and call.to_e164 is not None
    ):
        # The provider refused the request before anything rang (rate limit, its own
        # concurrency limit, unreachable): dial again soon, with the same attempt number.
        same_round = (
            # Instant leads reuse one job per person; count only this lead's calls.
            Call.idempotency_key.startswith(_round(call), autoescape=True)
            if c.kind == "instant"
            else true()
        )
        redials = int(
            await s.scalar(
                select(func.count())
                .select_from(Call)
                .where(
                    Call.campaign_contact_id == job.id,
                    Call.attempt_no == call.attempt_no,
                    Call.id != call.id,
                    same_round,
                )
            )
            or 0
        )
        if redials < settings.dial_error_retries:
            s.add(
                _next_call(
                    call,
                    job,
                    c,
                    call.attempt_no,
                    _retry_key(call, job, c, call.attempt_no, f":r{redials + 1}"),
                    now,
                )
            )
            job.status = "queued"
            job.next_attempt_at = now + DIAL_ERROR_RETRY
            await s.flush()
            return
    if call.end_reason == "vendor_credits" and await requeue_after_outage(s, call, now):
        return
    retryable_error = call.status == "failed" and bool(error.get("retryable"))
    retry = (
        not error.get("no_retry")  # e.g. lost after an ambiguous dial: it may have rung
        and (call.status in c.retry_on or retryable_error)
        and call.attempt_no < c.max_attempts
        and c.status in ("running", "paused", "scheduled")
        and call.to_e164 is not None
    )
    if retry and c.kind == "instant" and call.to_e164 is not None:
        rung = await lead_calls_today(s, call.organization_id, call.to_e164, now)
        retry = rung < MAX_LEAD_CALLS_PER_DAY
    if retry:
        attempt = call.attempt_no + 1
        s.add(_next_call(call, job, c, attempt, _retry_key(call, job, c, attempt), now))
        job.status = "queued"
        job.next_attempt_at = now + timedelta(minutes=c.retry_interval_min)
    else:
        job.status, job.next_attempt_at = "done", None
    await s.flush()
    if c.status in ("running", "stopping"):
        await finish_if_idle(s, c, now)


async def _contact_deleted(s: AsyncSession, contact_id: uuid.UUID) -> bool:
    return bool(
        await s.scalar(
            select(Contact.id).where(Contact.id == contact_id, Contact.deleted_at.is_not(None))
        )
    )


async def requeue_after_outage(s: AsyncSession, call: Call, now: datetime) -> bool:
    """The voice vendor had no credits, so this person heard no agent. Ring them once more later,
    without using up an attempt. Called when the call ends and when the voice-engine reports
    why it ended, whichever comes last."""
    if call.campaign_contact_id is None or call.campaign_id is None or call.to_e164 is None:
        return False
    job = await s.get(CampaignContact, call.campaign_contact_id, with_for_update=True)
    c = await s.get(Campaign, call.campaign_id)
    if job is None or c is None or c.status not in ("running", "paused", "scheduled"):
        return False
    if c.kind == "instant" and (
        await lead_calls_today(s, call.organization_id, call.to_e164, now) >= MAX_LEAD_CALLS_PER_DAY
    ):
        return False
    if call.contact_id is not None and await _contact_deleted(s, call.contact_id):
        return False
    key = _retry_key(call, job, c, call.attempt_no, ":outage")
    if call.idempotency_key.endswith(":outage") or await s.scalar(
        select(Call.id).where(Call.idempotency_key == key)
    ):
        return False
    s.add(_next_call(call, job, c, call.attempt_no, key, now))
    job.status, job.updated_at = "queued", now
    job.next_attempt_at = now + timedelta(minutes=max(c.retry_interval_min, 15))
    await s.flush()
    return True


def _round(call: Call) -> str:
    """The key of the first call of this round (`lead:<id>` for an instant lead)."""
    return call.idempotency_key.split("#", 1)[0]


def _retry_key(
    call: Call, job: CampaignContact, c: Campaign, attempt: int, suffix: str = ""
) -> str:
    """Idempotency key of a retry or redial. A list campaign has one round per job. An instant
    campaign starts a new round on the same job each time the person leaves their number
    again, so its keys carry the round (else the second round's retry repeats the first's)."""
    if c.kind == "instant":
        return f"{_round(call)}#{attempt}{suffix}"
    return f"call:{job.id}:{attempt}{suffix}"


def _next_call(  # noqa: PLR0917
    call: Call, job: CampaignContact, c: Campaign, attempt: int, key: str, now: datetime
) -> Call:
    return Call(
        organization_id=call.organization_id,
        campaign_id=call.campaign_id,
        campaign_contact_id=job.id,
        contact_id=call.contact_id,
        agent_version_id=c.agent_version_id,
        phone_number_id=call.phone_number_id,
        attempt_no=attempt,
        provider=call.provider,
        from_e164=call.from_e164,
        to_e164=call.to_e164,
        status="queued",
        idempotency_key=key,
        queued_at=now,
    )


async def handle_provider_event(
    s: AsyncSession,
    call_id: uuid.UUID,
    status: str,
    settings: ApiSettings,
    *,
    hangup_cause: str | None = None,
    occurred_at: datetime | None = None,
    source: Source = "provider",
    reason: str = "",
) -> Outcome:
    """A provider fact about a call (ring, answer, hangup). Caller sets the tenant and commits.
    `source="reconciler"` for facts the reconciler read from the provider's API."""
    when = occurred_at or datetime.now(UTC)
    outcome = await apply_transition(
        s, call_id, status, source=source, occurred_at=when, reason=reason
    )
    if outcome.applied and status in TERMINAL:
        call = await s.get(Call, call_id)
        assert call is not None  # noqa: S101  (just transitioned)
        call.hangup_cause = call.hangup_cause or hangup_cause
        await on_call_ended(s, call, settings, when)
    return outcome
