"""Campaign CRUD, preflight and lifecycle actions (call-lifecycle.md section 2)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.agents.models import Agent, AgentVersion
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import service as billing
from app.modules.calls.models import IN_FLIGHT_STATUSES, Call
from app.modules.calls.service import cancel_queued
from app.modules.calls.state import TERMINAL
from app.modules.campaigns import checks
from app.modules.campaigns.models import Campaign, CampaignContact, DispatchRegistry
from app.modules.campaigns.schemas import (
    LIVE_EDITABLE,
    Audience,
    CampaignCreate,
    CampaignOut,
    CampaignSummary,
    CampaignUpdate,
    Preflight,
    Progress,
    ReasonOut,
)
from app.modules.compliance.dnd import DndChecker
from app.modules.compliance.gate import MESSAGES, Reason
from app.modules.compliance.models import PhoneNumber
from app.modules.contacts.models import Contact, ContactTag

PREFLIGHT_LIMIT = 10_000
USUAL_FROM = 10  # calls needed before we say what a campaign usually uses
START_GRACE = timedelta(minutes=2)  # filling in the form took a moment


def _reasons(reasons: Sequence[Reason]) -> list[ReasonOut]:
    return [ReasonOut(code=r.value, message=MESSAGES[r]) for r in reasons]


# ---------- reads ----------


async def get_campaign(
    session: AsyncSession, ctx: OrgContext, campaign_id: uuid.UUID, *, lock: bool = False
) -> Campaign:
    stmt = select(Campaign).where(
        Campaign.id == campaign_id,
        Campaign.organization_id == ctx.organization_id,
        Campaign.deleted_at.is_(None),
    )
    row = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if row is None:
        raise AppError("campaign_not_found", "Campaign not found", 404)
    if lock and row.kind == "instant":
        raise instant_managed()
    return row


def instant_managed() -> AppError:
    """Instant-lead campaigns are run from their agent's Instant leads tab, not here."""
    return AppError(
        "instant_campaign",
        "This campaign calls instant leads. Change it on the agent's Instant leads tab.",
        409,
    )


async def progress_for(
    session: AsyncSession, campaign_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Progress]:
    out: dict[uuid.UUID, Progress] = defaultdict(Progress)
    if not campaign_ids:
        return out
    jobs = await session.execute(
        select(CampaignContact.campaign_id, CampaignContact.status, func.count())
        .where(CampaignContact.campaign_id.in_(campaign_ids))
        .group_by(CampaignContact.campaign_id, CampaignContact.status)
    )
    for cid, status, n in jobs:
        p = out[cid]
        setattr(p, status, int(n))
        p.total += int(n)
    calls = await session.execute(
        select(Call.campaign_id, Call.status, func.count())
        .where(Call.campaign_id.in_(campaign_ids), Call.status != "queued")
        .group_by(Call.campaign_id, Call.status)
    )
    for call_campaign, status, n in calls:
        if call_campaign is None:
            continue
        if status in TERMINAL:
            out[call_campaign].outcomes[status] = int(n)
        else:
            out[call_campaign].calls_in_flight += int(n)
    return out


async def summaries(session: AsyncSession, campaigns: Sequence[Campaign]) -> list[CampaignSummary]:
    progress = await progress_for(session, [c.id for c in campaigns])
    meta = await _agent_meta(session, campaigns)
    return [
        CampaignSummary(
            id=c.id,
            name=c.name,
            status=c.status,  # type: ignore[arg-type]
            call_category=c.call_category,  # type: ignore[arg-type]
            agent_id=c.agent_id,
            agent_name=meta[c.id][0],
            agent_version_no=meta[c.id][1],
            priority=c.priority,
            progress=progress[c.id],
            start_at=c.start_at,
            launched_at=c.launched_at,
            created_at=c.created_at,
        )
        for c in campaigns
    ]


async def _agent_meta(
    session: AsyncSession, campaigns: Sequence[Campaign]
) -> dict[uuid.UUID, tuple[str, int | None]]:
    versions = {c.agent_version_id for c in campaigns}
    rows = (
        await session.execute(
            select(AgentVersion.id, Agent.name, AgentVersion.version_no)
            .join(Agent, Agent.id == AgentVersion.agent_id)
            .where(AgentVersion.id.in_(versions))
        )
    ).all()
    by_version = {vid: (name, no) for vid, name, no in rows}
    return {c.id: by_version.get(c.agent_version_id, ("(deleted agent)", None)) for c in campaigns}


async def campaign_out(session: AsyncSession, c: Campaign) -> CampaignOut:
    (summary,) = await summaries(session, [c])
    number = await session.get(PhoneNumber, c.phone_number_id) if c.phone_number_id else None
    return CampaignOut(
        **summary.model_dump(),
        description=c.description,
        agent_version_id=c.agent_version_id,
        phone_number_id=c.phone_number_id,
        phone_number=number.e164 if number else None,
        content_category=c.content_category,
        audience=Audience.model_validate(c.audience),
        timezone=c.timezone,
        window_start=c.window_start,
        window_end=c.window_end,
        weekdays=list(c.weekdays),
        max_concurrent=c.max_concurrent,
        max_attempts=c.max_attempts,
        retry_interval_min=c.retry_interval_min,
        retry_on=list(c.retry_on),
        stopped_at=c.stopped_at,
        completed_at=c.completed_at,
        updated_at=c.updated_at,
    )


# ---------- create / edit ----------


async def _published_agent(
    session: AsyncSession, ctx: OrgContext, agent_id: uuid.UUID
) -> tuple[Agent, uuid.UUID]:
    agent = (
        await session.execute(
            select(Agent).where(
                Agent.id == agent_id,
                Agent.organization_id == ctx.organization_id,
                Agent.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if agent is None:
        raise AppError("agent_not_found", "Agent not found", 404, {"field": "agent_id"})
    if agent.current_version_id is None:
        raise AppError(
            "agent_not_published",
            "Publish the agent before using it in a campaign",
            422,
            {"field": "agent_id"},
        )
    return agent, agent.current_version_id


async def _check_number(session: AsyncSession, ctx: OrgContext, number_id: uuid.UUID) -> None:
    number = await session.get(PhoneNumber, number_id)
    if number is None or number.organization_id != ctx.organization_id:
        raise AppError(
            "phone_number_not_found", "Calling number not found", 404, {"field": "phone_number_id"}
        )


async def create_campaign(
    session: AsyncSession, ctx: OrgContext, body: CampaignCreate, request: Request
) -> Campaign:
    _, version_id = await _published_agent(session, ctx, body.agent_id)
    if body.phone_number_id:
        await _check_number(session, ctx, body.phone_number_id)
    data = body.model_dump(mode="python")
    data["audience"] = body.audience.model_dump()
    campaign = Campaign(
        organization_id=ctx.organization_id,
        agent_version_id=version_id,
        created_by=ctx.user.id,
        **data,
    )
    session.add(campaign)
    await session.flush()
    record(
        session,
        action=actions.CAMPAIGN_CREATED,
        entity_type="campaign",
        entity_id=campaign.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"name": campaign.name, "call_category": campaign.call_category},
        request=request,
    )
    return campaign


async def update_campaign(
    session: AsyncSession, ctx: OrgContext, c: Campaign, body: CampaignUpdate, request: Request
) -> Campaign:
    changes = body.model_dump(exclude_unset=True, mode="python")
    refresh = changes.pop("refresh_agent_version", False)
    if c.status in ("stopped", "completed"):
        raise AppError("campaign_finished", "A finished campaign cannot be edited", 409)
    if c.status != "draft":
        locked = (set(changes) - LIVE_EDITABLE) | ({"refresh_agent_version"} if refresh else set())
        if locked:
            raise AppError(
                "campaign_launched",
                "Once launched, only the name, description, priority and concurrency can change. "
                "Duplicate the campaign to change the rest.",
                409,
                {"fields": sorted(locked)},
            )
    before: dict[str, Any] = {}
    if "agent_id" in changes or refresh:
        _, version_id = await _published_agent(session, ctx, changes.get("agent_id", c.agent_id))
        before["agent_version_id"] = str(c.agent_version_id)
        c.agent_version_id = version_id
    if changes.get("phone_number_id"):
        await _check_number(session, ctx, changes["phone_number_id"])
    if "audience" in changes and changes["audience"] is not None:
        changes["audience"] = Audience.model_validate(changes["audience"]).model_dump()
    for key, value in changes.items():
        if value is None and key not in ("phone_number_id", "content_category"):
            continue
        before[key] = getattr(c, key)
        setattr(c, key, value)
    # The same rules as on create, applied to the merged result.
    merged = {k: getattr(c, k) for k in CampaignCreate.model_fields if k not in ("audience",)} | {
        "audience": c.audience
    }
    try:
        valid = CampaignCreate.model_validate(merged)
    except ValidationError as e:
        said = [x["msg"].removeprefix("Value error, ") for x in e.errors()]
        raise AppError("invalid_campaign", ". ".join(dict.fromkeys(said)), 422) from e
    c.content_category = valid.content_category
    c.weekdays = valid.weekdays
    c.retry_on = list(valid.retry_on)
    c.name = valid.name
    c.updated_at = datetime.now(UTC)
    record(
        session,
        action=actions.CAMPAIGN_UPDATED,
        entity_type="campaign",
        entity_id=c.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={k: _jsonable(v) for k, v in before.items()},
        after={k: _jsonable(getattr(c, k)) for k in before},
        request=request,
    )
    return c


def _jsonable(v: Any) -> Any:
    if isinstance(v, uuid.UUID):
        return str(v)
    return v.isoformat() if hasattr(v, "isoformat") else v


async def duplicate_campaign(
    session: AsyncSession, ctx: OrgContext, c: Campaign, request: Request
) -> Campaign:
    if c.kind == "instant":
        raise instant_managed()
    fields = {k: getattr(c, k) for k in CampaignCreate.model_fields}
    fields["name"] = f"{c.name} (copy)"[:120]
    body = CampaignCreate.model_validate(fields)
    copy = await create_campaign(session, ctx, body, request)
    record(
        session,
        action=actions.CAMPAIGN_DUPLICATED,
        entity_type="campaign",
        entity_id=copy.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"from_campaign_id": str(c.id)},
        request=request,
    )
    return copy


async def delete_campaign(
    session: AsyncSession, ctx: OrgContext, c: Campaign, request: Request
) -> None:
    if c.status not in ("draft", "stopped", "completed"):
        raise AppError("campaign_active", "Stop the campaign before deleting it", 409)
    c.deleted_at = datetime.now(UTC)
    await session.execute(delete(DispatchRegistry).where(DispatchRegistry.campaign_id == c.id))
    record(
        session,
        action=actions.CAMPAIGN_DELETED,
        entity_type="campaign",
        entity_id=c.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )


# ---------- preflight and launch ----------


def _audience_filter(audience: dict[str, Any]) -> Any:
    cond = (
        (Contact.deleted_at.is_(None))
        & (Contact.status == "active")
        & (Contact.phone_e164.is_not(None))
    )
    tags = audience.get("tags") or []
    if not audience.get("all") and tags:
        cond = cond & Contact.id.in_(select(ContactTag.contact_id).where(ContactTag.tag.in_(tags)))
    return cond


async def preflight(
    session: AsyncSession, c: Campaign, settings: ApiSettings, dnd: DndChecker
) -> Preflight:
    """What would happen if the campaign started now: campaign-level blockers and, for the
    audience (first 10,000 contacts), how many are callable and why the rest are not."""
    now = datetime.now(UTC)
    inputs = await checks.load_inputs(session, c, settings)
    campaign_reasons = inputs.campaign_reasons(now)
    version = await checks.published_version(session, c.agent_version_id)
    filt = _audience_filter(c.audience)
    total = int(
        (
            await session.execute(
                select(func.count())
                .select_from(Contact)
                .where(Contact.organization_id == c.organization_id, filt)
            )
        ).scalar_one()
    )
    contacts = list(
        (
            await session.execute(
                select(Contact)
                .where(Contact.organization_id == c.organization_id, filt)
                .order_by(Contact.created_at)
                .limit(PREFLIGHT_LIMIT)
            )
        ).scalars()
    )
    views = await checks.gate_contacts(session, c.organization_id, contacts, c, dnd)
    blocked: dict[str, int] = defaultdict(int)
    callable_now = 0
    will_call: list[uuid.UUID] = []
    for contact in contacts:
        result = inputs.check(views[contact.id], now)
        if result.allowed:
            callable_now += 1
        hers = [r for r in result.reasons if r in checks.CONTACT_REASONS]
        for r in hers:
            blocked[r.value] += 1
        if not set(hers) - checks.TIME_REASONS:  # outside the hours = called later
            will_call.append(contact.id)
    reasons = _reasons(campaign_reasons)
    if version is None:
        reasons.append(
            ReasonOut(code="agent_version_missing", message="The agent version is gone.")
        )
    if total == 0:
        reasons.append(ReasonOut(code="audience_empty", message="No active contacts match."))
    start, end = inputs.window()
    return Preflight(
        ready=not reasons,
        campaign_reasons=reasons,
        audience_total=total,
        audience_checked=len(contacts),
        callable_now=callable_now if not campaign_reasons else 0,
        blocked=dict(sorted(blocked.items(), key=lambda kv: -kv[1])),
        temporary=sorted(r.value for r in checks.TIME_REASONS),
        window={"start": start, "end": end},
        **await _launch_facts(
            session, c, version, will_call, more=max(0, total - len(contacts)), now=now
        ),
    )


async def _launch_facts(
    session: AsyncSession,
    c: Campaign,
    version: AgentVersion | None,
    people: list[uuid.UUID],
    *,
    more: int,
    now: datetime,
) -> dict[str, Any]:
    """How many people a start calls, what it can cost, and who was rung only just now."""
    n = len(people) + more
    max_s = int((version.config if version else {}).get("max_call_duration_s") or 300)
    pulses = -(-max_s // billing.PULSE_S)  # the phone company bills every started 30 seconds
    recent = await session.scalar(
        select(func.count(func.distinct(Call.contact_id))).where(
            Call.organization_id == c.organization_id,
            Call.dispatched_at >= now - timedelta(hours=24),
            Call.contact_id.in_(people),
        )
    )
    calls, used_s = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(billing.billed_seconds()), 0))
            .select_from(Call)
            .join(AgentVersion, AgentVersion.id == Call.agent_version_id)
            .where(
                Call.organization_id == c.organization_id,
                Call.campaign_id.is_not(None),
                Call.dispatched_at >= now - timedelta(days=90),
                Call.ended_at.is_not(None),
                AgentVersion.agent_id == c.agent_id,
            )
        )
    ).one()
    return {
        "will_call": n,
        "called_last_day": int(recent or 0),
        "credits_left": float(await billing.credits_left(session, c.organization_id, now)),
        "credits_max": n * pulses * billing.PULSE_S / 60,
        "credits_usual": (
            round(n * int(used_s) / int(calls) / 60, 1) if calls >= USUAL_FROM else None
        ),
    }


async def launch(
    session: AsyncSession,
    ctx: OrgContext,
    c: Campaign,
    settings: ApiSettings,
    request: Request,
    *,
    start_at: datetime | None = None,
) -> int:
    """Start now or schedule. Caller holds the campaign row lock. In one transaction: validate,
    create a job and a queued first call per audience contact, register with the dispatcher.
    Returns the number of jobs created. Calls are placed later by the dispatcher."""
    if c.status != "draft":
        raise AppError(
            "campaign_already_launched",
            f"This campaign is already {c.status}",
            409,
            {"status": c.status},
        )
    now = datetime.now(UTC)
    if start_at is not None and start_at < now - START_GRACE:
        raise AppError(
            "start_in_past",
            "This start time is already over. Pick a later time, or start the campaign now.",
            422,
            {"field": "start_at"},
        )
    inputs = await checks.load_inputs(session, c, settings)
    reasons = _reasons(inputs.campaign_reasons(now))
    if await checks.published_version(session, c.agent_version_id) is None:
        reasons.append(
            ReasonOut(code="agent_version_missing", message="The agent version is gone.")
        )
    if reasons:
        raise AppError(
            "campaign_not_ready",
            "The campaign can't start yet. Fix these first.",
            422,
            {"reasons": [r.model_dump() for r in reasons]},
        )
    number = inputs.number_row
    assert number is not None  # campaign_reasons includes number_missing  # noqa: S101
    first_at = start_at if start_at and start_at > now else now
    jobs = await _create_jobs(session, c, number, first_at)
    if jobs == 0:
        raise AppError("audience_empty", "No active contacts match this campaign's audience", 422)
    c.status = "scheduled" if first_at > now else "running"
    c.start_at = first_at
    c.launched_at = now
    c.updated_at = now
    await session.execute(
        insert(DispatchRegistry)
        .values(campaign_id=c.id, organization_id=c.organization_id)
        .on_conflict_do_nothing()
    )
    record(
        session,
        action=actions.CAMPAIGN_SCHEDULED if c.status == "scheduled" else actions.CAMPAIGN_STARTED,
        entity_type="campaign",
        entity_id=c.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"jobs": jobs, "start_at": first_at.isoformat(), "status": c.status},
        request=request,
    )
    return jobs


async def _create_jobs(
    session: AsyncSession, c: Campaign, number: PhoneNumber, first_at: datetime
) -> int:
    """INSERT ... SELECT, so a large audience is one statement each. ON CONFLICT makes a
    repeated launch create nothing (unique campaign+contact and call idempotency key)."""
    tags = c.audience.get("tags") or []
    everyone = bool(c.audience.get("all")) or not tags
    created = await session.execute(
        text(
            "INSERT INTO campaign_contacts "
            "(id, organization_id, campaign_id, contact_id, status, attempts, next_attempt_at,"
            " blocked_reasons, created_at, updated_at) "
            "SELECT gen_random_uuid(), c.organization_id, :cid, c.id, 'queued', 0, :first_at,"
            " '{}', now(), now() "
            "FROM contacts c WHERE c.organization_id = :org AND c.deleted_at IS NULL "
            "AND c.status = 'active' AND c.phone_e164 IS NOT NULL "
            "AND (:everyone OR EXISTS (SELECT 1 FROM contact_tags t "
            "     WHERE t.contact_id = c.id AND t.tag = ANY(CAST(:tags AS varchar[])))) "
            "ON CONFLICT (campaign_id, contact_id) DO NOTHING RETURNING id"
        ),
        {
            "cid": c.id,
            "org": c.organization_id,
            "first_at": first_at,
            "everyone": everyone,
            "tags": tags,
        },
    )
    count = len(created.all())
    await session.execute(
        text(
            "INSERT INTO calls "
            "(id, organization_id, campaign_id, campaign_contact_id, contact_id, agent_version_id,"
            " phone_number_id, attempt_no, direction, provider, from_e164, to_e164, status,"
            " idempotency_key, blocked_reasons, queued_at, created_at, updated_at) "
            "SELECT gen_random_uuid(), cc.organization_id, cc.campaign_id, cc.id, cc.contact_id,"
            " :version, :number_id, 1, 'outbound', :provider, :from_e164, c.phone_e164, 'queued',"
            " 'call:' || cc.id || '\\:1', '{}', now(), now(), now() "  # \\: = a literal colon
            "FROM campaign_contacts cc JOIN contacts c ON c.id = cc.contact_id "
            "WHERE cc.campaign_id = :cid AND cc.attempts = 0 AND cc.status = 'queued' "
            "ON CONFLICT DO NOTHING"
        ),
        {
            "cid": c.id,
            "version": c.agent_version_id,
            "number_id": number.id,
            "provider": number.provider,
            "from_e164": number.e164,
        },
    )
    return count


# ---------- lifecycle actions ----------


def _audit_action(
    session: AsyncSession, ctx: OrgContext, c: Campaign, action: str, request: Request, **after: Any
) -> None:
    record(
        session,
        action=action,
        entity_type="campaign",
        entity_id=c.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"status": c.status, **after},
        request=request,
    )


async def pause(session: AsyncSession, ctx: OrgContext, c: Campaign, request: Request) -> None:
    if c.status == "paused":
        return
    if c.status not in ("running", "scheduled"):
        raise AppError("invalid_transition", f"A {c.status} campaign can't be paused", 409)
    c.status, c.updated_at = "paused", datetime.now(UTC)
    _audit_action(session, ctx, c, actions.CAMPAIGN_PAUSED, request)


async def resume(session: AsyncSession, ctx: OrgContext, c: Campaign, request: Request) -> None:
    if c.status in ("running", "scheduled"):
        return
    if c.status != "paused":
        raise AppError("invalid_transition", f"A {c.status} campaign can't be resumed", 409)
    now = datetime.now(UTC)
    c.status = "scheduled" if c.start_at and c.start_at > now else "running"
    c.updated_at = now
    _audit_action(session, ctx, c, actions.CAMPAIGN_RESUMED, request)


async def stop(
    session: AsyncSession, ctx: OrgContext, c: Campaign, reason: str, request: Request
) -> int:
    """Cancel every queued call now; live calls finish (status `stopping` until they do)."""
    if c.status in ("stopping", "stopped"):
        return 0
    if c.status not in ("running", "paused", "scheduled"):
        raise AppError("invalid_transition", f"A {c.status} campaign can't be stopped", 409)
    now = datetime.now(UTC)
    c.status, c.updated_at = "stopping", now
    await session.flush()
    cancelled = await cancel_queued(
        session, ctx.organization_id, campaign_id=c.id, reason=reason or "campaign stopped"
    )
    await finish_if_idle(session, c, now)
    _audit_action(
        session, ctx, c, actions.CAMPAIGN_STOPPED, request, calls_cancelled=cancelled, reason=reason
    )
    return cancelled


async def finish_if_idle(session: AsyncSession, c: Campaign, now: datetime) -> bool:
    """stopping -> stopped once no call is in flight; running -> completed once no job is left.
    Removes the campaign from the dispatch registry. Returns True if it finished."""
    if c.status == "stopping":
        live = await session.scalar(
            select(func.count())
            .select_from(Call)
            .where(Call.campaign_id == c.id, Call.status.in_(IN_FLIGHT_STATUSES))
        )
        if live:
            return False
        # Jobs still queued (skipped by cancel_queued because a dispatcher held them) end here.
        await cancel_queued(session, c.organization_id, campaign_id=c.id, reason="campaign stopped")
        c.status, c.stopped_at = "stopped", now
    elif c.status == "running":
        if c.kind == "instant":
            return False  # always on: new leads keep joining
        open_jobs = await session.scalar(
            select(func.count())
            .select_from(CampaignContact)
            .where(
                CampaignContact.campaign_id == c.id,
                CampaignContact.status.in_(("queued", "active")),
            )
        )
        if open_jobs:
            return False
        c.status, c.completed_at = "completed", now
    else:
        return False
    c.updated_at = now
    await session.execute(delete(DispatchRegistry).where(DispatchRegistry.campaign_id == c.id))
    return True
