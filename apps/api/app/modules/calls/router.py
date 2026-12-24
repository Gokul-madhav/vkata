"""Calls API (Phase 5): list, detail with the state history, provider webhooks and recordings,
a short-lived recording link, and the "call my test number" action.

Rights: list/detail Viewer (numbers masked in the list); recording link and test calls Manager.
Raw webhook payloads (which hold phone numbers) are shown to managers only.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import ColumnElement, case, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.api.deps import (
    Manager,
    RedisDep,
    SessionDep,
    SettingsDep,
    StorageDep,
    TelephonyDep,
    Viewer,
)
from app.common.phones import InvalidPhone, mask, normalize_in
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.agents.models import AgentVersion
from app.modules.analysis.models import CallAnalysis
from app.modules.analytics.filters import CallFilters, call_filters
from app.modules.analytics.service import answer_counts
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import load_org
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.calls.costs import UsageItem, call_cost
from app.modules.calls.explain import called_at, why_not_called
from app.modules.calls.models import (
    IN_FLIGHT_STATUSES,
    Call,
    CallEvent,
    CallWebhookEvent,
    Recording,
    TestNumber,
)
from app.modules.calls.schemas import (
    AgentRef,
    CallAppointmentOut,
    CallCostOut,
    CallDetail,
    CallEventOut,
    CallListItem,
    CallPage,
    CallSummary,
    CallViews,
    FollowUpOut,
    NamedRef,
    RecordingLink,
    RecordingOut,
    TestCallRequest,
    TestNumberCreate,
    TestNumberOut,
    TranscriptSegmentOut,
    TurnMetricOut,
    UsageOut,
    WebhookOut,
)
from app.modules.calls.test_call import place_test_call
from app.modules.campaigns.models import Campaign, CampaignContact
from app.modules.contacts.models import Contact
from app.modules.conversations.models import (
    FollowUpTask,
    TranscriptSegment,
    TurnMetric,
    UsageRecord,
)
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization

router = APIRouter(tags=["calls"])
RECORDING_LINK_S = 300


def _summary(c: Call, due: datetime | None = None) -> CallSummary:
    return CallSummary(
        id=c.id,
        campaign_id=c.campaign_id,
        contact_id=c.contact_id,
        attempt_no=c.attempt_no,
        provider=c.provider,
        direction=c.direction,
        to_masked=mask(c.to_e164),
        status=c.status,
        outcome=c.outcome,
        queued_at=c.queued_at,
        called_at=called_at(c, due),
        answered_at=c.answered_at,
        ended_at=c.ended_at,
        duration_s=c.duration_s,
        billed_duration_s=c.billed_duration_s,
    )


async def _get_call(session: SessionDep, org_id: uuid.UUID, call_id: uuid.UUID) -> Call:
    call = await session.get(Call, call_id)
    if call is None or call.organization_id != org_id:
        raise AppError("call_not_found", "Call not found", 404)
    return call


TERMINAL_WITH_COST = ("completed", "no_answer", "busy", "failed")


def _cost(settings: ApiSettings, c: Call, usage: list[UsageItem]) -> CallCostOut | None:
    """Cost of a finished call that reached the provider; None otherwise."""
    if c.status not in TERMINAL_WITH_COST or (
        c.cost_amount is None and not c.billed_duration_s and not usage
    ):
        return None
    cost = call_cost(
        settings,
        provider_cost=c.cost_amount,
        provider_currency=c.cost_currency,
        billed_s=c.billed_duration_s,
        duration_s=c.duration_s,
        usage=usage,
    )
    return CallCostOut.model_validate(cost, from_attributes=True)


async def _usage_by_call(
    session: SessionDep, call_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[UsageItem]]:
    out: dict[uuid.UUID, list[UsageItem]] = {i: [] for i in call_ids}
    if not call_ids:
        return out
    rows = await session.execute(
        select(
            UsageRecord.call_id, UsageRecord.metric, UsageRecord.quantity, UsageRecord.source
        ).where(UsageRecord.call_id.in_(call_ids))
    )
    for call_id, metric, quantity, source in rows.all():
        if call_id is not None:
            out[call_id].append(UsageItem(metric, quantity, source))
    return out


SORTS = {
    "queued_at": case(  # the time the list shows: explain.called_at
        (Call.status == "queued", func.greatest(Call.queued_at, CampaignContact.next_attempt_at)),
        else_=func.coalesce(Call.dispatched_at, Call.ended_at, Call.queued_at),
    ),
    "duration": Call.duration_s,
    "status": Call.status,
}


VIEW = r"^(live|interested|unanswered|incoming|problems)$"
GOOD_OUTCOMES = ("interested", "meeting_scheduled")


def _view(name: str) -> ColumnElement[bool]:
    """The quick views of the calls page."""
    if name == "live":
        return Call.status.in_(IN_FLIGHT_STATUSES)  # a queued call is not live yet
    if name == "interested":
        ca = aliased(CallAnalysis)
        return exists().where(ca.call_id == Call.id, ca.outcome.in_(GOOD_OUTCOMES))
    if name == "unanswered":
        return Call.status.in_(("no_answer", "busy"))
    if name == "incoming":
        return Call.direction == "inbound"
    return Call.status.in_(("failed", "blocked_compliance"))  # problems


async def _conditions(
    session: SessionDep, org_id: uuid.UUID, filters: CallFilters, q: str | None
) -> list[ColumnElement[bool]]:
    """The filters plus the search: the contact's name or the last digits of the number."""
    org = await session.get(Organization, org_id)
    f = dataclasses.replace(filters, tz=org.timezone if org else filters.tz)
    cond = f.conditions(org_id)
    if q and q.strip():
        term = q.strip()
        digits = "".join(ch for ch in term if ch.isdigit())
        named = aliased(Contact)  # the page query joins Contact itself
        match: list[ColumnElement[bool]] = [
            exists().where(named.id == Call.contact_id, named.name.ilike(f"%{term}%"))
        ]
        if len(digits) >= 3:
            match.append(Call.to_e164.like(f"%{digits}"))
        cond.append(or_(*match))
    return cond


@router.get("/calls/views", response_model=CallViews)
async def call_views(
    ctx: Viewer,
    session: SessionDep,
    filters: Annotated[CallFilters, Depends(call_filters)],
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> CallViews:
    """Counts for the quick views, with the same filters and search as the list."""
    cond = await _conditions(session, ctx.organization_id, filters, q)
    names = ("live", "interested", "unanswered", "incoming", "problems")
    row = (
        await session.execute(
            select(
                func.count(),
                *(func.count().filter(_view(n)) for n in names),
                func.count().filter(Call.answered_at.is_not(None)),
                func.coalesce(func.sum(Call.duration_s), 0),
                *answer_counts(),
            )
            .select_from(Call)
            .where(*cond)
        )
    ).one()
    keys = ("all", *names, "answered", "talk_s")
    *numbers, picked_up, dialled = (int(v) for v in row)
    return CallViews(
        **dict(zip(keys, numbers, strict=True)),
        answer_rate=round(picked_up / dialled, 4) if dialled else None,
    )


@router.get("/calls", response_model=CallPage)
async def list_calls(
    ctx: Viewer,
    session: SessionDep,
    settings: SettingsDep,
    filters: Annotated[CallFilters, Depends(call_filters)],
    q: Annotated[str | None, Query(max_length=100)] = None,
    view: Annotated[str | None, Query(pattern=VIEW)] = None,
    sort: Annotated[str, Query(pattern=r"^-?(queued_at|duration|status)$")] = "-queued_at",
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
) -> CallPage:
    """Call history (Phase 8): server-side filter, search, sort and pages."""
    cond = await _conditions(session, ctx.organization_id, filters, q)
    if view:
        cond.append(_view(view))
    total = int(await session.scalar(select(func.count()).select_from(Call).where(*cond)) or 0)
    column = SORTS[sort.lstrip("-")]
    order = column.desc().nulls_last() if sort.startswith("-") else column.asc().nulls_last()
    stmt = (
        select(
            Call,
            Contact.name,
            Campaign.name,
            AgentVersion.agent_id,
            AgentVersion.name,
            CallAnalysis.outcome,
            CallAnalysis.buying_intent,
            CallAnalysis.sentiment,
            CallAnalysis.summary,
            CampaignContact.next_attempt_at,
        )
        .outerjoin(Contact, Contact.id == Call.contact_id)
        .outerjoin(Campaign, Campaign.id == Call.campaign_id)
        .outerjoin(AgentVersion, AgentVersion.id == Call.agent_version_id)
        .outerjoin(CallAnalysis, CallAnalysis.call_id == Call.id)
        .outerjoin(CampaignContact, CampaignContact.id == Call.campaign_contact_id)
        .where(*cond)
        .order_by(order, Call.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await session.execute(stmt)).all()
    usage = await _usage_by_call(session, [r[0].id for r in rows])
    items = [
        CallListItem(
            **_summary(c, due).model_dump(),
            contact_name=person or None,
            campaign_name=campaign_name,
            agent_id=agent_id,
            agent_name=agent_name,
            analysis_outcome=outcome,
            buying_intent=intent,
            sentiment=mood,
            cost_inr=cost.total_inr if (cost := _cost(settings, c, usage[c.id])) else None,
            summary=text or None,
            reason=why_not_called(c),
            hangup_cause=c.hangup_cause,
        )
        for c, person, campaign_name, agent_id, agent_name, outcome, intent, mood, text, due in rows
    ]
    return CallPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/calls/{call_id}", response_model=CallDetail)
async def get_call(
    call_id: uuid.UUID, ctx: Viewer, session: SessionDep, settings: SettingsDep
) -> CallDetail:
    call = await _get_call(session, ctx.organization_id, call_id)
    job = (
        await session.get(CampaignContact, call.campaign_contact_id)
        if call.campaign_contact_id
        else None
    )
    events = (
        await session.execute(
            select(CallEvent)
            .where(CallEvent.call_id == call.id)
            # Insertion order is the order the machine saw them (late events included).
            .order_by(CallEvent.created_at, CallEvent.occurred_at)
        )
    ).scalars()
    hooks = (
        await session.execute(
            select(CallWebhookEvent)
            .where(CallWebhookEvent.call_id == call.id)
            .order_by(CallWebhookEvent.received_at)
        )
    ).scalars()
    recs = (
        await session.execute(
            select(Recording).where(Recording.call_id == call.id).order_by(Recording.created_at)
        )
    ).scalars()
    manager = ctx.role.at_least(Role.MANAGER)
    segments = (
        await session.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.call_id == call.id)
            .order_by(TranscriptSegment.seq)
        )
    ).scalars()
    turns = (
        await session.execute(
            select(TurnMetric).where(TurnMetric.call_id == call.id).order_by(TurnMetric.turn_no)
        )
    ).scalars()
    usage = list(
        (
            await session.execute(
                select(UsageRecord)
                .where(UsageRecord.call_id == call.id)
                .order_by(UsageRecord.metric)
            )
        ).scalars()
    )
    followups = (
        await session.execute(
            select(FollowUpTask)
            .where(FollowUpTask.call_id == call.id)
            .order_by(FollowUpTask.created_at)
        )
    ).scalars()
    zone = ZoneInfo((await load_org(session, call.organization_id)).timezone)
    booked = (
        await session.scalars(
            select(Appointment)
            .where(Appointment.call_id == call.id)
            .order_by(Appointment.starts_at)
        )
    ).all()
    contact = await session.get(Contact, call.contact_id) if call.contact_id else None
    campaign = await session.get(Campaign, call.campaign_id) if call.campaign_id else None
    version = await session.get(AgentVersion, call.agent_version_id)
    return CallDetail(
        **_summary(call, job.next_attempt_at if job else None).model_dump(),
        contact=NamedRef(id=contact.id, name=contact.name or "(no name)") if contact else None,
        campaign=NamedRef(id=campaign.id, name=campaign.name) if campaign else None,
        agent=AgentRef(id=version.agent_id, name=version.name, version_no=version.version_no)
        if version
        else None,
        agent_version_id=call.agent_version_id,
        from_e164=call.from_e164,
        to_e164=call.to_e164,
        provider_call_id=call.provider_call_id,
        provider_request_id=call.provider_request_id,
        hangup_cause=call.hangup_cause,
        hangup_source=call.hangup_source,
        cost_amount=call.cost_amount,
        cost_currency=call.cost_currency,
        error=call.error,
        blocked_reasons=list(call.blocked_reasons),
        events=[
            CallEventOut(
                from_status=e.from_status,
                to_status=e.to_status,
                source=e.source,
                reason=e.reason,
                ignored=e.ignored,
                occurred_at=e.occurred_at,
            )
            for e in events
        ],
        webhooks=[
            WebhookOut(
                id=h.id,
                event_type=h.event_type,
                signature_valid=h.signature_valid,
                received_at=h.received_at,
                processed_at=h.processed_at,
                process_error=h.process_error,
                payload=h.payload if manager else {},
            )
            for h in hooks
        ],
        recordings=[
            RecordingOut(
                id=r.id,
                status=r.status,
                duration_s=r.duration_s,
                size_bytes=r.size_bytes,
                attempts=r.attempts,
                last_error=r.last_error,
                stored=r.status == "stored",
            )
            for r in recs
        ],
        end_reason=call.end_reason,
        transcript=[TranscriptSegmentOut.model_validate(t, from_attributes=True) for t in segments],
        turn_metrics=[TurnMetricOut.model_validate(t, from_attributes=True) for t in turns],
        usage=[UsageOut.model_validate(u, from_attributes=True) for u in usage],
        followups=[FollowUpOut.model_validate(f, from_attributes=True) for f in followups],
        appointments=[
            CallAppointmentOut(
                id=a.id,
                date=f"{a.starts_at.astimezone(zone):%Y-%m-%d}",
                time=f"{a.starts_at.astimezone(zone):%H:%M}",
                status=a.status,
                name=a.name,
                details=a.details,
            )
            for a in booked
        ],
        cost=_cost(settings, call, [UsageItem(u.metric, u.quantity, u.source) for u in usage]),
    )


@router.get("/calls/{call_id}/recordings/{recording_id}/url", response_model=RecordingLink)
async def recording_link(
    call_id: uuid.UUID,
    recording_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    storage: StorageDep,
    request: Request,
) -> RecordingLink:
    call = await _get_call(session, ctx.organization_id, call_id)
    rec = await session.get(Recording, recording_id)
    if rec is None or rec.call_id != call.id or rec.status != "stored" or not rec.s3_key:
        raise AppError("recording_not_found", "Recording not available", 404)
    url = await asyncio.to_thread(storage.presigned_get_url, rec.s3_key, RECORDING_LINK_S)
    record(
        session,
        action=actions.RECORDING_ACCESSED,
        entity_type="recording",
        entity_id=rec.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )
    await session.commit()
    return RecordingLink(url=url, expires_in_s=RECORDING_LINK_S)


@router.post("/calls/test", response_model=CallSummary, status_code=202)
async def test_call(
    body: TestCallRequest,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    provider: TelephonyDep,
    request: Request,
) -> CallSummary:
    call_id = await place_test_call(
        session,
        ctx,
        body,
        settings=settings,
        redis=redis,
        provider=provider,
        sessionmaker=request.app.state.sessionmaker,
        request=request,
    )
    call = await session.get(Call, call_id, populate_existing=True)
    assert call is not None  # noqa: S101
    return _summary(call)


def _test_number_out(n: TestNumber) -> TestNumberOut:
    return TestNumberOut(
        id=n.id, e164=n.e164, label=n.label, consent_note=n.consent_note, created_at=n.created_at
    )


@router.get("/test-numbers", response_model=list[TestNumberOut])
async def list_test_numbers(ctx: Manager, session: SessionDep) -> list[TestNumberOut]:
    rows = await session.execute(
        select(TestNumber)
        .where(TestNumber.organization_id == ctx.organization_id)
        .order_by(TestNumber.created_at)
    )
    return [_test_number_out(n) for n in rows.scalars()]


@router.post("/test-numbers", response_model=TestNumberOut, status_code=201)
async def add_test_number(
    body: TestNumberCreate, ctx: Manager, session: SessionDep, request: Request
) -> TestNumberOut:
    """A phone the org may place test calls to. The manager confirms the person agreed."""
    if not body.consent_confirmed:
        raise AppError(
            "consent_required",
            "Confirm that the person agreed to receive test calls from an AI agent.",
            422,
            {"field": "consent_confirmed"},
        )
    try:
        e164 = normalize_in(body.number)
    except InvalidPhone as e:
        raise AppError("invalid_phone", str(e), 422, {"field": "number"}) from e
    row = TestNumber(
        organization_id=ctx.organization_id,
        e164=e164,
        label=body.label,
        consent_note=body.consent_note,
        added_by=ctx.user.id,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError as e:
        await session.rollback()
        raise AppError("duplicate_test_number", "This number is already a test number.", 409) from e
    record(
        session,
        action=actions.TEST_NUMBER_ADDED,
        entity_type="test_number",
        entity_id=row.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"number": mask(e164), "label": body.label},
        request=request,
    )
    await session.commit()
    await session.refresh(row)
    return _test_number_out(row)


@router.delete("/test-numbers/{number_id}", status_code=204)
async def remove_test_number(
    number_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> Response:
    row = await session.get(TestNumber, number_id)
    if row is None or row.organization_id != ctx.organization_id:
        raise AppError("test_number_not_found", "Test number not found", 404)
    await session.delete(row)
    record(
        session,
        action=actions.TEST_NUMBER_REMOVED,
        entity_type="test_number",
        entity_id=number_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={"number": mask(row.e164)},
        request=request,
    )
    await session.commit()
    return Response(status_code=204)
