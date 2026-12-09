"""Live campaign view (Phase 8): Redis pub/sub -> authenticated WebSocket -> browser.

Publishing: the call state machine marks the campaign on the session (`mark_changed`); after
the transaction COMMITS, a SQLAlchemy hook publishes one message per changed campaign on
`campaign-live:<campaign_id>`. Nothing is published for a rolled-back change, and the message
carries no personal data (ids only): subscribers re-read the snapshot from the database.

Subscribing: the browser gets a single-use ticket (60 s) from
POST /campaigns/{id}/live-ticket, then opens WS /api/v1/ws/campaigns/{id}?ticket=... The
ticket names the org, the user and the campaign; anything else is closed with code 4403.
"""

from __future__ import annotations

import json
import logging
import secrets
import uuid
from datetime import datetime
from functools import cache
from typing import Any

import redis as sync_redis
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.common.phones import mask
from app.modules.calls.models import IN_FLIGHT_STATUSES, Call
from app.modules.campaigns.models import Campaign, CampaignContact

log = logging.getLogger(__name__)

CHANNEL = "campaign-live:{}"
TICKET_PREFIX = "campaign-live-ticket:v1:"
TICKET_TTL_S = 60
_KEY = "live_campaigns_changed"


def new_ticket() -> str:
    return secrets.token_urlsafe(32)


def mark_changed(session: AsyncSession | Session, campaign_id: uuid.UUID | None) -> None:
    if campaign_id is not None:
        session.info.setdefault(_KEY, set()).add(str(campaign_id))


@cache
def _client(url: str) -> sync_redis.Redis:
    return sync_redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)


_configured: dict[str, str] = {}


def configure(redis_url: str) -> None:
    """The api (create_app) sets its Redis URL; elsewhere (worker) settings come from env."""
    _configured["url"] = redis_url


def _redis_url() -> str:
    if "url" in _configured:
        return _configured["url"]
    from app.core.settings import get_settings  # noqa: PLC0415  (settings read lazily)

    return get_settings().redis_url


@event.listens_for(Session, "after_commit")
def _publish(session: Session) -> None:
    changed = session.info.pop(_KEY, None)
    if not changed:
        return
    try:
        client = _client(_redis_url())
        for cid in changed:
            client.publish(CHANNEL.format(cid), json.dumps({"campaign_id": cid}))
    except Exception:
        log.warning("live campaign publish failed")


@event.listens_for(Session, "after_rollback")
def _discard(session: Session) -> None:
    session.info.pop(_KEY, None)


async def snapshot(session: AsyncSession, campaign: Campaign) -> dict[str, Any]:
    """What the live view shows: call counts by status, job counts, calls in flight and the
    latest ended calls. Numbers are masked."""
    by_status = {
        str(s): int(n)
        for s, n in (
            await session.execute(
                select(Call.status, func.count())
                .where(Call.campaign_id == campaign.id)
                .group_by(Call.status)
            )
        ).all()
    }
    jobs = {
        str(s): int(n)
        for s, n in (
            await session.execute(
                select(CampaignContact.status, func.count())
                .where(CampaignContact.campaign_id == campaign.id)
                .group_by(CampaignContact.status)
            )
        ).all()
    }

    def row(c: Call) -> dict[str, Any]:
        return {
            "id": str(c.id),
            "to_masked": mask(c.to_e164),
            "status": c.status,
            "attempt_no": c.attempt_no,
            "dispatched_at": _iso(c.dispatched_at),
            "answered_at": _iso(c.answered_at),
            "ended_at": _iso(c.ended_at),
            "duration_s": c.duration_s,
        }

    live = (
        await session.scalars(
            select(Call)
            .where(Call.campaign_id == campaign.id, Call.status.in_(IN_FLIGHT_STATUSES))
            .order_by(Call.dispatched_at.desc().nulls_last())
            .limit(50)
        )
    ).all()
    recent = (
        await session.scalars(
            select(Call)
            .where(Call.campaign_id == campaign.id, Call.ended_at.is_not(None))
            .order_by(Call.ended_at.desc())
            .limit(10)
        )
    ).all()
    return {
        "type": "snapshot",
        "campaign": {"id": str(campaign.id), "name": campaign.name, "status": campaign.status},
        "calls_by_status": by_status,
        "contacts_by_status": jobs,
        "counts": {
            "queued": by_status.get("queued", 0),
            "ringing": sum(by_status.get(s, 0) for s in ("validating", "initiating", "ringing")),
            "in_progress": by_status.get("answered", 0) + by_status.get("in_progress", 0),
            "completed": by_status.get("completed", 0),
            "not_connected": sum(
                by_status.get(s, 0)
                for s in ("no_answer", "busy", "failed", "cancelled", "blocked_compliance")
            ),
        },
        "live_calls": [row(c) for c in live],
        "recent_calls": [row(c) for c in recent],
    }


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None
