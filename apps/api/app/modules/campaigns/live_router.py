"""Live campaign view endpoints (Phase 8). See campaigns/live.py for the design."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import RedisDep, SessionDep, Viewer
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.campaigns.live import CHANNEL, TICKET_PREFIX, TICKET_TTL_S, new_ticket, snapshot
from app.modules.campaigns.models import Campaign

log = logging.getLogger(__name__)
router = APIRouter(tags=["campaigns"])

HEARTBEAT_S = 10.0
CLOSE_UNAUTHORISED = 4401
CLOSE_FORBIDDEN = 4403


class LiveTicket(BaseModel):
    ticket: str
    ws_path: str
    expires_in_s: int


@router.post("/campaigns/{campaign_id}/live-ticket", response_model=LiveTicket)
async def live_ticket(
    campaign_id: uuid.UUID, ctx: Viewer, session: SessionDep, redis: RedisDep
) -> LiveTicket:
    c = await session.get(Campaign, campaign_id)
    if c is None or c.organization_id != ctx.organization_id or c.deleted_at is not None:
        raise AppError("campaign_not_found", "Campaign not found", 404)
    ticket = new_ticket()
    payload = {
        "organization_id": str(ctx.organization_id),
        "user_id": str(ctx.user.id),
        "campaign_id": str(campaign_id),
    }
    await redis.set(TICKET_PREFIX + ticket, json.dumps(payload), ex=TICKET_TTL_S)
    return LiveTicket(
        ticket=ticket,
        ws_path=f"/api/v1/ws/campaigns/{campaign_id}",
        expires_in_s=TICKET_TTL_S,
    )


async def _send_snapshot(
    ws: WebSocket,
    sm: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> bool:
    async with sm() as s:
        await set_tenant(s, org_id=org_id)
        c = await s.get(Campaign, campaign_id)
        if c is None or c.organization_id != org_id:
            return False
        await ws.send_json(await snapshot(s, c))
    return True


@router.websocket("/ws/campaigns/{campaign_id}")
async def live_campaign(
    ws: WebSocket, campaign_id: uuid.UUID, ticket: str = Query(max_length=100)
) -> None:
    settings: ApiSettings = ws.app.state.settings
    redis: Redis = ws.app.state.redis
    sm = ws.app.state.sessionmaker
    await ws.accept()
    origin = ws.headers.get("origin")
    if origin and origin not in settings.cors_origin_list:
        await ws.close(code=CLOSE_FORBIDDEN, reason="origin not allowed")
        return
    raw = await redis.getdel(TICKET_PREFIX + ticket)  # single use
    if raw is None:
        await ws.close(code=CLOSE_UNAUTHORISED, reason="ticket missing or expired")
        return
    claims = json.loads(raw)
    org_id = uuid.UUID(claims["organization_id"])
    if claims["campaign_id"] != str(campaign_id) or not await _send_snapshot(
        ws, sm, org_id, campaign_id
    ):
        await ws.close(code=CLOSE_FORBIDDEN, reason="not your campaign")
        return

    sub = Redis.from_url(settings.redis_url)
    pubsub = sub.pubsub()
    await pubsub.subscribe(CHANNEL.format(campaign_id))

    async def client_gone() -> None:
        with contextlib.suppress(WebSocketDisconnect):
            while True:
                await ws.receive_text()  # the browser sends nothing; this ends on close

    watcher = asyncio.create_task(client_gone())
    try:
        while not watcher.done():
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=HEARTBEAT_S)
            # Drain a burst (many calls changing at once) into one snapshot.
            while msg is not None:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.2)
            if watcher.done() or not await _send_snapshot(ws, sm, org_id, campaign_id):
                break
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        watcher.cancel()
        await pubsub.unsubscribe()
        await pubsub.aclose()
        await sub.aclose()
