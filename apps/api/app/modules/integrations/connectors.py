"""Shared by the app connectors (Google Calendar, WhatsApp, Slack, HubSpot): errors, the "already
sent" check and phone masking. Each connector has `deliver(Job)`; delivery.py picks it by kind."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt
from app.core.settings import ApiSettings
from app.modules.calls.models import Call
from app.modules.integrations.models import Integration, OutboundDelivery

TEST_CALL_PREFIX = "test:"  # calls/test_call.py: "Ring my phone" and other test calls


class ConnectorError(Exception):
    """`reconnect`: the stored access no longer works; the card shows it until reconnected."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = True,
        reconnect: bool = False,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.reconnect = reconnect
        self.status = status


class Skipped(Exception):
    """Nothing to send for this event, on purpose. The delivery log shows the reason."""


@dataclass
class Job:
    session: AsyncSession
    http: httpx.AsyncClient
    settings: ApiSettings
    integration: Integration
    delivery: OutboundDelivery
    event: dict[str, Any]
    now: datetime

    @property
    def data(self) -> dict[str, Any]:
        return self.event.get("data") or {}

    @property
    def config(self) -> dict[str, Any]:
        return self.integration.config or {}

    def secret(self) -> str:
        if not self.integration.credentials_encrypted:
            raise ConnectorError("Not connected.", retryable=False, reconnect=True)
        return decrypt(self.settings, self.integration.credentials_encrypted)


async def send(
    http: httpx.AsyncClient, method: str, url: str, *, once: bool = False, **kw: Any
) -> httpx.Response:
    """`once`: the request makes something new (a message, a note). If the answer never came it
    may have worked, so it is not tried again by itself: better one missing than two sent."""
    try:
        return await http.request(method, url, **kw)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
        raise ConnectorError(f"Could not be reached ({type(e).__name__}).") from e
    except httpx.HTTPError as e:
        if once:
            raise ConnectorError(
                "No answer came back, so it may or may not have been sent. Check before replaying.",
                retryable=False,
            ) from e
        raise ConnectorError(f"Connection failed ({type(e).__name__}).") from e


async def already_sent(
    job: Job, *, call_id: str | None = None, phone: str | None = None, hours: int = 24 * 30
) -> bool:
    """Was this kind of event already sent by this connector, for this call or phone number?
    Skipped ones don't count. A replay by a person always sends."""
    d = job.delivery
    if d.replay_of is not None:
        return False
    q = select(OutboundDelivery.id).where(
        OutboundDelivery.organization_id == d.organization_id,
        OutboundDelivery.integration_id == d.integration_id,
        OutboundDelivery.event_type == d.event_type,
        OutboundDelivery.status == "succeeded",
        OutboundDelivery.last_error.is_(None),
        OutboundDelivery.created_at > job.now - timedelta(hours=hours),
        OutboundDelivery.id != d.id,
    )
    ref = OutboundDelivery.payload["call_id"].astext
    if call_id is not None:
        q = q.where(ref == call_id)
    if phone is not None:
        q = q.join(Call, cast(Call.id, String) == ref).where(Call.to_e164 == phone)
    return (await job.session.scalar(q.limit(1))) is not None


async def is_test_call(session: AsyncSession, call_id: str | None) -> bool:
    call = await session.get(Call, uuid.UUID(call_id)) if call_id else None
    return call is not None and call.idempotency_key.startswith(TEST_CALL_PREFIX)


def mask(phone: str | None) -> str:
    if not phone:
        return ""
    return phone[:3] + "*" * max(0, len(phone) - 7) + phone[-4:]


def person_phone(data: dict[str, Any]) -> str | None:
    """The customer's number in an event body (a call, a follow-up or a booking)."""
    found = data.get("to") or data.get("phone") or (data.get("contact") or {}).get("phone")
    return str(found) if found else None


def person_name(data: dict[str, Any]) -> str:
    return str(data.get("name") or (data.get("contact") or {}).get("name") or "")
