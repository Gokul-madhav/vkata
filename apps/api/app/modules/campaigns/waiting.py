"""Why the people of a running campaign still wait: shown on the campaign page. For showing
only; the dispatcher (dispatcher.py) decides each time it picks calls."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.settings import ApiSettings
from app.modules.billing import service as billing
from app.modules.calls.models import Call, CallEvent
from app.modules.campaigns import checks
from app.modules.campaigns.dispatcher import (
    BUSY_NUMBER_RETRY,
    OUTSIDE_WINDOW,
    free_capacity,
    just_rung,
    number_on_a_call,
)
from app.modules.campaigns.models import Campaign, CampaignContact
from app.modules.campaigns.schemas import Waiting
from app.modules.compliance.dnd import FailClosedDnd
from app.modules.contacts.models import Contact


async def why_waiting(
    session: AsyncSession, settings: ApiSettings, c: Campaign, now: datetime
) -> list[Waiting]:
    if c.status != "running":
        return []
    last = aliased(Call)
    rung_at = (
        select(func.max(last.ended_at))
        .where(last.organization_id == Call.organization_id, last.to_e164 == Call.to_e164,
               last.ended_at > now - BUSY_NUMBER_RETRY)
        .correlate(Call)
        .scalar_subquery()
    )  # fmt: skip
    put_back = (
        select(CallEvent.reason)
        .where(CallEvent.call_id == Call.id, CallEvent.to_status == "queued")
        .order_by(CallEvent.occurred_at.desc(), CallEvent.created_at.desc())
        .limit(1)
        .correlate(Call)
        .scalar_subquery()
    )
    due = CampaignContact.next_attempt_at
    why = case(
        (and_(due > now, put_back == OUTSIDE_WINDOW), "hours"),
        (and_(due > now, CampaignContact.attempts > 0), "retry"),
        (due > now, "recent"),
        (just_rung(now), "recent"),
        (number_on_a_call(), "on_call"),
        else_="next",
    ).label("why")
    # When it can be tried: its own time, or five minutes after the last call to the number.
    at = case((due > now, due), (just_rung(now), rung_at + BUSY_NUMBER_RETRY)).label("at")
    jobs = (
        select(why, at)
        .select_from(Call)
        .join(CampaignContact, CampaignContact.id == Call.campaign_contact_id)
        .where(
            Call.campaign_id == c.id, Call.status == "queued", CampaignContact.status == "queued"
        )
        .subquery()
    )
    rows = (
        await session.execute(
            select(jobs.c.why, func.count(), func.min(jobs.c.at)).group_by(jobs.c.why)
        )
    ).all()
    if not rows:
        return []
    if await billing.dial_block_reason(session, c.organization_id, now) is not None:
        return [Waiting(why="credits", people=sum(int(n) for _, n, _ in rows), at=None)]
    out = {w: Waiting(why=w, people=int(n), at=t) for w, n, t in rows}
    if "next" in out:
        nxt = out["next"]
        opens = await _opens_at(session, settings, c, now)
        if opens is not None:  # the dispatcher puts them back a few at a time
            out.pop("next")
            hours = out.setdefault("hours", Waiting(why="hours", people=0, at=opens))
            hours.people += nxt.people
        elif await free_capacity(session, settings, c, now) <= 0:
            nxt.why = "lines"
    return sorted(out.values(), key=lambda w: -w.people)


async def _opens_at(
    session: AsyncSession, settings: ApiSettings, c: Campaign, now: datetime
) -> datetime | None:
    """When the calling hours open again, if they are closed now (seen for the next person)."""
    contact = await session.scalar(
        select(Contact)
        .join(CampaignContact, CampaignContact.contact_id == Contact.id)
        .where(CampaignContact.campaign_id == c.id, CampaignContact.status == "queued",
               CampaignContact.next_attempt_at <= now)
        .order_by(CampaignContact.next_attempt_at)
        .limit(1)
    )  # fmt: skip
    if contact is None:
        return None
    inputs = await checks.load_inputs(session, c, settings)
    view = (await checks.gate_contacts(session, c.organization_id, [contact], c, FailClosedDnd()))[
        contact.id
    ]
    if not set(inputs.check(view, now).reasons) & checks.TIME_REASONS:
        return None
    return checks.next_allowed_at(inputs, view, now)
