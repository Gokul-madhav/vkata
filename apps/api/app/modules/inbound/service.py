"""Incoming calls: someone phones one of the business's numbers and its agent answers.

How a call is answered (Plivo waits for this XML, so it runs inline, no outside requests):
1. Plivo POSTs the Application's Answer URL (`/telephony/plivo/inbound/answer`) with From, To
   and CallUUID, signed with its V3 signature (checked by the router).
2. `inbound_routes` maps the dialled number (To) to the organization; everything after that
   runs in that organization's RLS context.
3. The number's answering agent must be published and the org's plan must have minutes left;
   else a short sentence is spoken and the call ends.
4. A `calls` row is made with direction `inbound`. As for every call, `to_e164` is the person
   (here: the caller) and `from_e164` is our number, so opt-out, erasure, masking and the
   "one live call per person" rule work unchanged. The caller becomes a contact.
5. The call takes a concurrency slot like an outgoing one (provider, org limits). If none is
   free the caller hears "all lines are busy".
6. The same XML as an answered outgoing call connects it to the voice-engine (disclosures,
   stream, recording).

The hangup arrives on the Application's Hangup URL and is processed like any hangup callback.
Incoming calls need no consent, DND or calling-window check: the person called the business.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.agents.models import Agent
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import service as billing
from app.modules.calls.models import IN_FLIGHT_STATUSES, Call, CallEvent
from app.modules.campaigns.dispatcher import acquire_slot, handle_provider_event
from app.modules.compliance.models import PhoneNumber
from app.modules.contacts.models import Contact
from app.modules.contacts.service import existing_by_phone
from app.modules.inbound.models import InboundRoute
from app.modules.telephony.plivo import xml
from app.modules.telephony.processing import FollowUp, connect_xml

log = logging.getLogger(__name__)

NOT_IN_SERVICE = "Sorry, this number is not taking calls right now. Please try again later."
NO_MINUTES = "Sorry, we can't take your call right now. Please try again later."
ALL_BUSY = "Sorry, all our lines are busy right now. Please call again in a few minutes."
ON_A_CALL = "Sorry, we are already on a call with this number. Please try again shortly."


def e164(raw: str | None) -> str | None:
    """Plivo sends numbers as digits without "+" (sometimes with it). Hidden or odd caller
    ids (anonymous, too short) give None."""
    digits = re.sub(r"\D", "", raw or "")
    return f"+{digits}" if 8 <= len(digits) <= 15 else None


# ---------- which numbers an agent answers ----------


@dataclass(frozen=True)
class NumberRow:
    number: PhoneNumber
    agent_name: str | None


async def numbers_for(session: AsyncSession, org_id: uuid.UUID) -> list[NumberRow]:
    rows = (
        await session.execute(
            select(PhoneNumber, Agent.name)
            .outerjoin(
                Agent, (Agent.id == PhoneNumber.inbound_agent_id) & Agent.deleted_at.is_(None)
            )
            .where(PhoneNumber.organization_id == org_id)
            .order_by(PhoneNumber.created_at)
        )
    ).all()
    return [NumberRow(n, name) for n, name in rows]


async def set_numbers(
    session: AsyncSession,
    ctx: OrgContext,
    agent: Agent,
    phone_number_ids: list[uuid.UUID],
    request: Request,
) -> list[PhoneNumber]:
    """This agent answers exactly these numbers (moving them from another agent if needed).
    Returns the numbers it answers now."""
    wanted = set(phone_number_ids)
    rows = list(
        (
            await session.execute(
                select(PhoneNumber)
                .where(PhoneNumber.organization_id == ctx.organization_id)
                .with_for_update()
            )
        ).scalars()
    )
    by_id = {n.id: n for n in rows}
    missing = wanted - by_id.keys()
    if missing:
        raise AppError("phone_number_not_found", "Calling number not found", 404)
    for n in rows:
        if n.id in wanted and n.status != "active":
            raise AppError(
                "phone_number_inactive", f"{n.e164} is switched off. Turn it on first.", 422
            )
    before = sorted(str(n.id) for n in rows if n.inbound_agent_id == agent.id)
    for n in rows:
        if n.id in wanted:
            n.inbound_agent_id = agent.id
        elif n.inbound_agent_id == agent.id:
            n.inbound_agent_id = None
    await session.flush()
    await sync_routes(session, ctx.organization_id)
    record(
        session,
        action=actions.INBOUND_NUMBERS_SET,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={"numbers": before},
        after={"numbers": sorted(str(i) for i in wanted)},
        request=request,
    )
    return [n for n in rows if n.inbound_agent_id == agent.id]


async def sync_routes(session: AsyncSession, org_id: uuid.UUID) -> None:
    """Rebuild this org's routes from its numbers: one per active number with an agent.
    One rebuild at a time per org, so two can't insert the same number."""
    await session.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"inbound_routes:{org_id}")))
    )
    await session.execute(delete(InboundRoute).where(InboundRoute.organization_id == org_id))
    numbers = (
        await session.execute(
            select(PhoneNumber).where(
                PhoneNumber.organization_id == org_id,
                PhoneNumber.inbound_agent_id.is_not(None),
                PhoneNumber.status == "active",
            )
        )
    ).scalars()
    for n in numbers:
        session.add(InboundRoute(e164=n.e164, organization_id=org_id, phone_number_id=n.id))
    await session.flush()


async def agent_deleted(session: AsyncSession, ctx: OrgContext, agent: Agent) -> None:
    await session.execute(
        update(PhoneNumber)
        .where(
            PhoneNumber.organization_id == ctx.organization_id,
            PhoneNumber.inbound_agent_id == agent.id,
        )
        .values(inbound_agent_id=None)
    )
    await sync_routes(session, ctx.organization_id)


async def all_routes(session: AsyncSession) -> list[str]:
    """Every answering number of every org (global table; for the Plivo sync at start-up)."""
    return list((await session.execute(select(InboundRoute.e164))).scalars())


# ---------- answering ----------


async def answer(  # noqa: PLR0911  (one early return per refusal)
    s: AsyncSession,
    settings: ApiSettings,
    payload: dict[str, Any],
    *,
    provider: str = "plivo",
    now: datetime | None = None,
) -> tuple[str, list[FollowUp]]:
    """The Answer URL of an incoming call: XML that connects it to the agent, or a short
    sentence and hang up. Caller commits."""
    when = now or datetime.now(UTC)
    to = e164(payload.get("To"))
    caller = e164(payload.get("From"))
    provider_call_id = str(payload.get("CallUUID") or "")[:100] or None
    route = (
        (await s.execute(select(InboundRoute).where(InboundRoute.e164 == to))).scalar_one_or_none()
        if to
        else None
    )
    if route is None or provider_call_id is None:
        log.info("incoming call to a number with no agent", extra={"to": to})
        return xml.speak_hangup_response(NOT_IN_SERVICE), []
    org_id = route.organization_id
    await set_tenant(s, org_id=org_id)
    # Plivo may ask again for the same call, even while the first answer is still running:
    # one at a time per call, then answer a repeat the same way, once.
    await s.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"inbound:{provider_call_id}")))
    )
    existing = (
        await s.execute(
            select(Call)
            .where(Call.organization_id == org_id, Call.provider_call_id == provider_call_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status in ("answered", "in_progress"):
            return await connect_xml(s, settings, existing, provider, when, first_answer=False)
        return xml.hangup_response(), []

    number = await s.get(PhoneNumber, route.phone_number_id)
    agent = (
        await s.get(Agent, number.inbound_agent_id) if number and number.inbound_agent_id else None
    )
    if (
        number is None
        or number.status != "active"
        or agent is None
        or agent.deleted_at is not None
        or agent.current_version_id is None
    ):
        return xml.speak_hangup_response(NOT_IN_SERVICE), []
    if not await billing.inbound_allowed(s, settings, org_id, when):
        # The monthly "Incoming calls" add-on is not active (never bought, or ran out).
        log.info("incoming call refused: no incoming-calls add-on", extra={"org": str(org_id)})
        return xml.speak_hangup_response(NOT_IN_SERVICE), []
    if await billing.dial_block_reason(s, org_id, when):
        return xml.speak_hangup_response(NO_MINUTES), []
    if caller and await s.scalar(
        select(Call.id).where(
            Call.organization_id == org_id,
            Call.to_e164 == caller,
            Call.status.in_(IN_FLIGHT_STATUSES),
        )
    ):
        return xml.speak_hangup_response(ON_A_CALL), []

    contact = await _contact(s, org_id, caller)
    call = Call(
        id=uuid.uuid4(),
        organization_id=org_id,
        contact_id=contact.id if contact else None,
        agent_version_id=agent.current_version_id,
        phone_number_id=number.id,
        attempt_no=1,
        direction="inbound",
        provider=provider,
        provider_call_id=provider_call_id,
        from_e164=number.e164,
        to_e164=caller,
        status="ringing",
        idempotency_key=f"in:{provider}:{provider_call_id}",
        queued_at=when,
        dispatched_at=None,
        last_provider_event_at=when,
    )
    s.add(call)
    s.add(
        CallEvent(
            organization_id=org_id,
            call_id=call.id,
            from_status=None,
            to_status="ringing",
            source="provider",
            reason="incoming call",
            occurred_at=when,
        )
    )
    await s.flush()
    if not await acquire_slot(s, settings, call=call, c=None, provider=provider, now=when):
        await handle_provider_event(
            s, call.id, "busy", settings, occurred_at=when, reason="all lines busy"
        )
        return xml.speak_hangup_response(ALL_BUSY), []
    await handle_provider_event(s, call.id, "answered", settings, occurred_at=when)
    return await connect_xml(
        s, settings, call, provider, when, first_answer=True, ring_s=settings.inbound_ring_s
    )


async def _contact(s: AsyncSession, org_id: uuid.UUID, caller: str | None) -> Contact | None:
    if caller is None:
        return None
    contact = await existing_by_phone(s, org_id, caller)
    if contact is None:
        contact = Contact(organization_id=org_id, phone_e164=caller, source="inbound")
        s.add(contact)
        await s.flush()
    return contact


async def call_for_hangup(
    s: AsyncSession, payload: dict[str, Any]
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """(org, call) for the Application's hangup callback, or None if we never made a call row
    for it (it was refused before that)."""
    to = e164(payload.get("To"))
    provider_call_id = str(payload.get("CallUUID") or "")[:100]
    if not to or not provider_call_id:
        return None
    route = (
        await s.execute(select(InboundRoute).where(InboundRoute.e164 == to))
    ).scalar_one_or_none()
    if route is None:
        return None
    await set_tenant(s, org_id=route.organization_id)
    call_id = await s.scalar(
        select(Call.id).where(
            Call.organization_id == route.organization_id,
            Call.provider_call_id == provider_call_id,
            Call.direction == "inbound",
        )
    )
    return (route.organization_id, call_id) if call_id else None
