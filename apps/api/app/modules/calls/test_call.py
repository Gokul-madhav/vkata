""" "Call my test number" (master prompt 5B; Phase 5 manual test, ADR 0002 #12).

A one-off call from an agent's published version to a number in DIAL_ALLOWLIST (the developer's
own verified test phone) or in the org's test numbers (added in the app by a manager who
confirmed the person agreed to test calls; migration 0007), or to any other number when the
manager confirms on this very call that the person agreed (`consent_confirmed`: audited, and
limited per org by RATE_TEST_CALL_ORG). A number on the org's do-not-call list is never called.
It goes through the same machinery as a campaign call: the compliance gate (org KYC/A2P/DLT,
number series, calling window; the allow-list entry stands in for consent), the CPS meter, a
concurrency slot, the state machine and the provider. It has no campaign, so it is never
retried.
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import Request
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import OrgContext
from app.common import rate_limit
from app.common.phones import InvalidPhone, mask, normalize_in
from app.common.rate_limit import Limit
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import service as billing
from app.modules.calls.models import Call
from app.modules.calls.schemas import TestCallRequest
from app.modules.calls.state import apply_transition
from app.modules.calls.test_numbers import is_test_number
from app.modules.campaigns.dispatcher import Deps, acquire_slot, dial, dial_request, take_cps
from app.modules.campaigns.service import _published_agent
from app.modules.compliance import gate
from app.modules.compliance.dnd import FailClosedDnd
from app.modules.compliance.models import PhoneNumber
from app.modules.compliance.service import gate_number, gate_profile, get_profile, policy
from app.modules.contacts.models import Suppression
from app.modules.telephony.base import TelephonyProvider

CONFIRM_CONSENT = (
    "Confirm that this person agreed to get a call from your AI agent. Numbers saved as test "
    "numbers do not need this."
)


async def _require_public_address(http: httpx.AsyncClient, settings: ApiSettings) -> None:
    """On a developer's computer the phone company reaches us through the ngrok tunnel. When it
    is off, the phone would ring into silence and the call hang for minutes: say so instead."""
    if settings.environment in ("staging", "production") or not settings.public_api_url:
        return
    try:
        r = await http.get(f"{settings.public_api_url.rstrip('/')}/health", timeout=8)
        ok = r.status_code == 200
    except httpx.HTTPError:
        ok = False
    if not ok:
        raise AppError(
            "tunnel_down",
            "Phone calls are off: the phone company can't reach this computer. Start the ngrok "
            "tunnel (start-vakta.bat, answer Y), then call again.",
            503,
        )


async def place_test_call(
    session: AsyncSession,
    ctx: OrgContext,
    body: TestCallRequest,
    *,
    settings: ApiSettings,
    redis: Redis,
    provider: TelephonyProvider,
    sessionmaker: async_sessionmaker[AsyncSession],
    request: Request,
) -> uuid.UUID:
    try:
        to = normalize_in(body.to)
    except InvalidPhone as e:
        raise AppError("invalid_phone", str(e), 422, {"field": "to"}) from e
    approved = await is_test_number(session, ctx.organization_id, to)
    consented_now = not approved and to not in settings.dial_allowlist_set
    if consented_now and not body.consent_confirmed:
        raise AppError(
            "not_a_test_number",
            CONFIRM_CONSENT,
            422,
            {"field": "consent_confirmed"},
        )
    suppressed = await session.execute(
        select(Suppression.id).where(
            Suppression.organization_id == ctx.organization_id, Suppression.phone_e164 == to
        )
    )
    if suppressed.first() is not None:
        raise AppError(
            "number_suppressed", "This number is on your do-not-call list.", 422, {"field": "to"}
        )
    _agent, version_id = await _published_agent(session, ctx, body.agent_id)
    await billing.require_can_dial(session, ctx.organization_id)  # Phase 9 plan limits
    stmt = select(PhoneNumber).where(
        PhoneNumber.organization_id == ctx.organization_id, PhoneNumber.status == "active"
    )
    if body.phone_number_id is not None:
        stmt = stmt.where(PhoneNumber.id == body.phone_number_id)
    number = (await session.execute(stmt.order_by(PhoneNumber.created_at).limit(1))).scalar()
    now = datetime.now(UTC)
    result = gate.is_callable(
        contact=gate.Contact(
            consents=(gate.Consent("service", now, now + timedelta(days=1)),),
        ),
        campaign=gate.Campaign(call_category="service"),
        number=gate_number(number),
        profile=gate_profile(await get_profile(session, ctx.organization_id)),
        policy=policy(settings),
        now=now,
    )
    if not result.allowed:
        raise AppError(
            "call_not_allowed",
            "This call can't be placed yet.",
            422,
            {"reasons": [{"code": r.value, "message": gate.MESSAGES[r]} for r in result.reasons]},
        )
    assert number is not None  # noqa: S101  (the gate reports number_missing)
    if consented_now:
        await rate_limit.hit(
            redis,
            Limit.parse("test_call_org", settings.rate_test_call_org),
            str(ctx.organization_id),
        )
    if provider.name != "fake":
        await _require_public_address(request.app.state.http, settings)
    call = Call(
        organization_id=ctx.organization_id,
        agent_version_id=version_id,
        phone_number_id=number.id,
        provider=provider.name,
        from_e164=number.e164,
        to_e164=to,
        status="queued",
        idempotency_key=f"test:{uuid.uuid4().hex}",
        queued_at=now,
    )
    session.add(call)
    await session.flush()
    await apply_transition(session, call, "validating", source="api", reason="test call")
    try:
        await session.flush()
    except IntegrityError as e:
        await session.rollback()
        if "uq_calls_in_flight_per_phone" not in str(e.orig):
            raise
        raise AppError(
            "already_calling",
            "A call to this number is already running. Wait for it to end. If it got stuck, it "
            "closes by itself in about 15 minutes.",
            409,
            {"field": "to"},
        ) from e
    if not await take_cps(redis, provider.name, settings.provider_cps, now) or not (
        await acquire_slot(session, settings, call=call, c=None, provider=provider.name, now=now)
    ):
        await session.rollback()
        raise AppError("capacity_reached", "All lines are busy. Try again in a moment.", 429)
    await apply_transition(session, call, "initiating", source="dispatcher", reason="test call")
    record(
        session,
        action=actions.CALL_TEST_PLACED,
        entity_type="call",
        entity_id=call.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"to": mask(to), "consent_confirmed_on_call": consented_now},
        request=request,
    )
    dial_req = await dial_request(session, settings, call)
    if approved or consented_now:
        dial_req = dataclasses.replace(dial_req, approved_test_number=True)
    call_id = call.id
    await session.commit()
    await dial(
        Deps(
            sessionmaker=sessionmaker,
            redis=redis,
            settings=settings,
            provider=provider,
            dnd=FailClosedDnd(),
        ),
        dial_req,
    )
    return call_id
