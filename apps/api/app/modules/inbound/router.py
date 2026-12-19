"""`/api/v1/agents/{agent_id}/inbound`: which of the org's numbers this agent answers, and the
connection of those numbers to vkata at the phone company (Plivo)."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Manager, RedisDep, SessionDep, SettingsDep
from app.core.settings import ApiSettings
from app.modules.agents.models import Agent
from app.modules.agents.service import get_agent
from app.modules.billing import service as billing
from app.modules.inbound import service
from app.modules.telephony.plivo import inbound_app

log = logging.getLogger(__name__)
router = APIRouter(tags=["inbound"])
SYNC_KEY = "vkata:inbound-sync"


class NumberOut(BaseModel):
    id: uuid.UUID
    e164: str
    label: str
    series: str
    status: str
    answered_by: uuid.UUID | None
    answered_by_name: str | None


class Connection(BaseModel):
    ok: bool
    message: str
    checked_at: datetime | None = None
    failed: dict[str, str] = Field(default_factory=dict)


class InboundOut(BaseModel):
    agent_published: bool
    numbers: list[NumberOut]
    answering: list[str]  # E.164 numbers this agent answers
    connection: Connection
    test_mode: bool  # TELEPHONY_PROVIDER=fake: no real phone line
    # The monthly "Incoming calls" add-on: without it, calls hear "not taking calls".
    addon_required: bool
    addon_active: bool
    addon_until: datetime | None


class NumbersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone_number_ids: list[uuid.UUID] = Field(max_length=50)


async def _state(
    session: AsyncSession, settings: ApiSettings, redis: Any, agent: Agent
) -> InboundOut:
    rows = await service.numbers_for(session, agent.organization_id)
    raw = None
    try:
        raw = await redis.get(SYNC_KEY)
    except Exception:
        raw = None
    conn = (
        Connection.model_validate(json.loads(raw))
        if raw
        else Connection(ok=False, message="Not connected yet.")
    )
    if settings.telephony_provider != "plivo":
        conn = Connection(ok=True, message="Test mode: no real phone line.")
    until = await billing.addon_until(session, agent.organization_id, "inbound")
    return InboundOut(
        addon_required=settings.inbound_addon_required,
        addon_active=until is not None and until > datetime.now(UTC),
        addon_until=until,
        agent_published=agent.current_version_id is not None,
        numbers=[
            NumberOut(
                id=r.number.id,
                e164=r.number.e164,
                label=r.number.label,
                series=r.number.series,
                status=r.number.status,
                answered_by=r.number.inbound_agent_id if r.agent_name else None,
                answered_by_name=r.agent_name,
            )
            for r in rows
        ],
        answering=[r.number.e164 for r in rows if r.number.inbound_agent_id == agent.id],
        connection=conn,
        test_mode=settings.telephony_provider != "plivo",
    )


async def connect(session: AsyncSession, settings: ApiSettings, redis: Any) -> None:
    """Point every answering number at vkata (outside any open transaction) and keep the
    result for the agent page."""
    numbers = await service.all_routes(session)
    await session.commit()  # don't hold a transaction across the Plivo requests
    if not numbers:
        return  # nothing answers calls: leave the Plivo account alone
    result = await inbound_app.sync(settings, numbers)
    conn = Connection(
        ok=result.ok, message=result.message, checked_at=datetime.now(UTC), failed=result.failed
    )
    try:
        await redis.set(SYNC_KEY, conn.model_dump_json(), ex=7 * 86400)
    except Exception:
        log.warning("could not store the incoming-call connection status")


@router.get("/agents/{agent_id}/inbound", response_model=InboundOut)
async def get_inbound(
    agent_id: uuid.UUID, ctx: Manager, session: SessionDep, settings: SettingsDep, redis: RedisDep
) -> InboundOut:
    agent = await get_agent(session, ctx, agent_id)
    return await _state(session, settings, redis, agent)


@router.put("/agents/{agent_id}/inbound", response_model=InboundOut)
async def set_inbound(
    agent_id: uuid.UUID,
    body: NumbersIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    request: Request,
) -> InboundOut:
    agent = await get_agent(session, ctx, agent_id)
    await service.set_numbers(session, ctx, agent, body.phone_number_ids, request)
    await session.commit()
    if body.phone_number_ids:
        await connect(session, settings, redis)
    return await _state(session, settings, redis, agent)


@router.post("/agents/{agent_id}/inbound/connect", response_model=InboundOut)
async def reconnect(
    agent_id: uuid.UUID, ctx: Manager, session: SessionDep, settings: SettingsDep, redis: RedisDep
) -> InboundOut:
    """Connect the numbers again (e.g. after the public address changed)."""
    agent = await get_agent(session, ctx, agent_id)
    await connect(session, settings, redis)
    return await _state(session, settings, redis, agent)
