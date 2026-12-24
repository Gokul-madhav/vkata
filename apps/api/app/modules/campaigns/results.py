"""What a campaign brought: one result per person, taken from their calls.

A person called more than once counts once, by the call in which they spoke (else the last one).
"Reached" means the person said something: a call that was picked up in silence is `silent`.
"""

from __future__ import annotations

import uuid
from typing import Any, get_args

from pydantic import BaseModel
from sqlalchemy import Select, and_, case, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.phones import mask
from app.modules.analysis.models import CallAnalysis
from app.modules.analysis.schema import NO_SPEECH
from app.modules.appointments.models import Appointment
from app.modules.calls.explain import why_not_called
from app.modules.calls.models import Call
from app.modules.campaigns.models import CampaignContact
from app.modules.campaigns.schemas import Overview, Result
from app.modules.contacts.models import Contact, Suppression

REACHED: tuple[Result, ...] = (
    "opted_out",
    "booked",
    "interested",
    "callback",
    "not_interested",
    "talked",
)


class Person(BaseModel):
    contact_id: uuid.UUID
    name: str | None
    to_masked: str
    result: Result
    call_id: uuid.UUID | None
    summary: str | None
    # A call that failed: the web says why in the same words as the calls list.
    status: str | None = None
    reason: str = ""
    hangup_cause: str | None = None


class CampaignResults(BaseModel):
    reached: int
    counts: dict[Result, int]  # every person once
    items: list[Person]
    total: int  # people in the list asked for
    page: int
    page_size: int


def _people(campaign_id: uuid.UUID) -> Select[Any]:
    answered = Call.answered_at.is_not(None)
    spoke = and_(answered, func.coalesce(CallAnalysis.outcome, "") != NO_SPEECH)
    opted_out = or_(
        Call.end_reason == "opt_out", exists().where(Suppression.source_call_id == Call.id)
    )
    booked = or_(
        CallAnalysis.outcome == "meeting_scheduled",
        exists().where(Appointment.call_id == Call.id, Appointment.status != "cancelled"),
    )
    best = (
        select(
            Call.campaign_contact_id.label("job_id"),
            Call.id.label("call_id"),
            CallAnalysis.summary.label("summary"),
            case(
                (and_(answered, opted_out), "opted_out"),
                (and_(answered, booked), "booked"),
                (spoke & (CallAnalysis.outcome == "interested"), "interested"),
                (spoke & (CallAnalysis.outcome == "callback_requested"), "callback"),
                (spoke & (CallAnalysis.outcome == "not_interested"), "not_interested"),
                (spoke, "talked"),
                (answered, "silent"),
                else_="not_reached",
            ).label("result"),
        )
        .outerjoin(CallAnalysis, CallAnalysis.call_id == Call.id)
        .where(Call.campaign_id == campaign_id, Call.campaign_contact_id.is_not(None))
        .ext(distinct_on(Call.campaign_contact_id))
        .order_by(
            Call.campaign_contact_id, spoke.desc(), answered.desc(), Call.attempt_no.desc(), Call.id
        )
        .subquery()
    )
    got_through = best.c.result.not_in(("silent", "not_reached"))
    result = case(
        (
            and_(best.c.call_id.is_not(None), got_through, CampaignContact.status != "active"),
            best.c.result,
        ),
        (CampaignContact.status.in_(("queued", "active")), "waiting"),
        (best.c.call_id.is_not(None) & (CampaignContact.status != "blocked"), best.c.result),
        else_="skipped",  # a calling rule, or the campaign was stopped first
    )
    return (
        select(
            CampaignContact.id.label("job_id"),
            CampaignContact.status.label("job_status"),
            CampaignContact.contact_id,
            Contact.name,
            Contact.phone_e164,
            result.label("result"),
            best.c.call_id,
            best.c.summary,
        )
        .join(Contact, Contact.id == CampaignContact.contact_id)
        .outerjoin(best, best.c.job_id == CampaignContact.id)
        .where(CampaignContact.campaign_id == campaign_id)
    )


async def overview(
    session: AsyncSession, campaign_id: uuid.UUID
) -> tuple[Overview, dict[str, int]]:
    """What came of everybody, and how far the campaign is (people by job status). Both from one
    query, so that "Still to call" and "finished" on one page never disagree."""
    people = _people(campaign_id).subquery()
    rows = await session.execute(
        select(people.c.result, people.c.job_status, func.count()).group_by(
            people.c.result, people.c.job_status
        )
    )
    counts: dict[Result, int] = dict.fromkeys(get_args(Result), 0)
    jobs: dict[str, int] = {}
    for result, status, n in rows.all():
        counts[result] += int(n)
        jobs[status] = jobs.get(status, 0) + int(n)
    return Overview(reached=sum(counts[r] for r in REACHED), counts=counts), jobs


async def campaign_results(
    session: AsyncSession, campaign_id: uuid.UUID, only: Result | None, page: int, page_size: int
) -> CampaignResults:
    people = _people(campaign_id).subquery()
    counts = {
        str(r): int(n)
        for r, n in (
            await session.execute(select(people.c.result, func.count()).group_by(people.c.result))
        ).all()
    }
    order = case({r: i for i, r in enumerate(get_args(Result))}, value=people.c.result)
    stmt = select(people)
    if only:
        stmt = stmt.where(people.c.result == only)
    rows = (
        await session.execute(
            stmt.order_by(order, people.c.job_id).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()
    ids = [r.call_id for r in rows if r.call_id]
    calls = {c.id: c for c in await session.scalars(select(Call).where(Call.id.in_(ids)))}
    return CampaignResults(
        reached=sum(counts.get(r, 0) for r in REACHED),
        counts={r: counts.get(r, 0) for r in get_args(Result)},
        items=[
            Person(
                contact_id=r.contact_id,
                name=r.name or None,
                to_masked=mask(r.phone_e164),
                result=r.result,
                call_id=r.call_id,
                summary=r.summary or None,
                status=call.status if (call := calls.get(r.call_id)) else None,
                reason=why_not_called(call),
                hangup_cause=call.hangup_cause if call else None,
            )
            for r in rows
        ],
        total=counts.get(only, 0) if only else sum(counts.values()),
        page=page,
        page_size=page_size,
    )
