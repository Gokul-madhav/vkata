"""Delivering outbound events (Phase 9): webhook POSTs and integration calls, with retries.

- `claim` (beat, every few seconds): take due rows from the global delivery_queue with
  SKIP LOCKED and lease them, so two workers never send the same delivery at once.
- `deliver`: inside the delivery's tenant, build the body, send it, record the result.
  2xx = succeeded. Anything else (timeout, network error, non-2xx, unsafe address) is retried
  after BACKOFF_S[attempt] until WEBHOOK_MAX_ATTEMPTS, then failed. A failed or succeeded
  delivery can be replayed by an admin (a new delivery, same event id).

Logs and the delivery row hold status codes and short error classes only: never the body,
the response body, the secret or a token.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.crypto import decrypt
from app.core.settings import ApiSettings
from app.modules.integrations import google_calendar, google_sheets, hubspot, slack, whatsapp
from app.modules.integrations.connectors import ConnectorError, Job, Skipped
from app.modules.integrations.models import (
    DeliveryQueue,
    Integration,
    OutboundDelivery,
    WebhookEndpoint,
)
from app.modules.integrations.payloads import build
from app.modules.integrations.signing import UnsafeUrl, check_resolves_public, pinned, sign

# Wait before attempt n+1 (1 min, 5 min, 30 min, 2 h, 6 h): about 9 hours in all.
BACKOFF_S = (60, 300, 1800, 7200, 21600)
LEASE_S = 120
CONNECTORS = {
    google_sheets.KIND: google_sheets.deliver,
    google_calendar.KIND: google_calendar.deliver,
    whatsapp.KIND: whatsapp.deliver,
    slack.KIND: slack.deliver,
    hubspot.KIND: hubspot.deliver,
}
USER_AGENT = "vkata-webhooks/1"


def backoff_s(attempts: int) -> int:
    return BACKOFF_S[min(max(attempts, 1), len(BACKOFF_S)) - 1]


async def claim(
    sessionmaker: async_sessionmaker[AsyncSession], now: datetime | None = None, limit: int = 50
) -> list[tuple[uuid.UUID, uuid.UUID]]:
    at = now or datetime.now(UTC)
    async with sessionmaker() as s:
        rows = (
            (
                await s.execute(
                    select(DeliveryQueue)
                    .where(DeliveryQueue.due_at <= at)
                    .order_by(DeliveryQueue.due_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        out = []
        for r in rows:
            r.due_at = at + timedelta(seconds=LEASE_S)
            out.append((r.organization_id, r.delivery_id))
        await s.commit()
    return out


class _Failed(Exception):
    def __init__(self, error: str, status: int | None = None, *, retryable: bool = True) -> None:
        super().__init__(error)
        self.status = status
        self.retryable = retryable


async def _send_webhook(
    http: httpx.AsyncClient,
    settings: ApiSettings,
    endpoint: WebhookEndpoint,
    d: OutboundDelivery,
    body: bytes,
) -> int:
    try:
        address = await check_resolves_public(
            endpoint.url, allow_private=settings.webhook_allow_private_urls
        )
        url, host, extensions = pinned(endpoint.url, address)
    except UnsafeUrl as e:
        raise _Failed(str(e), retryable=False) from e
    except OSError as e:
        raise _Failed("The host name did not resolve.") from e
    except ValueError as e:  # an address nobody can send to: trying again never helps
        raise _Failed("The web address is not valid.", retryable=False) from e
    ts = int(time.time())
    secret = decrypt(settings, endpoint.secret_encrypted)
    headers = {
        **host,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "X-Vkata-Event": d.event_type,
        "X-Vkata-Event-Id": str(d.event_id),
        "X-Vkata-Delivery": str(d.id),
        "X-Vkata-Timestamp": str(ts),
        "X-Vkata-Signature": sign(secret, ts, body),
    }
    try:
        r = await http.post(
            url,
            content=body,
            headers=headers,
            extensions=extensions,
            timeout=settings.webhook_timeout_s,
            follow_redirects=False,
        )
    except httpx.TimeoutException as e:
        raise _Failed(f"Timed out after {settings.webhook_timeout_s:g} s.") from e
    except httpx.HTTPError as e:
        raise _Failed(f"Connection failed ({type(e).__name__}).") from e
    if not r.is_success:
        raise _Failed(f"The endpoint answered HTTP {r.status_code}.", r.status_code)
    return r.status_code


async def _attempt(
    session: AsyncSession,
    settings: ApiSettings,
    http: httpx.AsyncClient,
    d: OutboundDelivery,
    at: datetime,
) -> int | None:
    """Send once. Returns the HTTP status (webhooks) or None (integrations); raises _Failed."""
    event = await build(session, d)
    if event["data"] is None:
        raise _Failed("The record no longer exists.", retryable=False)
    if d.endpoint_id is not None:
        endpoint = await session.get(WebhookEndpoint, d.endpoint_id)
        if endpoint is None or not endpoint.active:
            raise _Failed("The endpoint is disabled or deleted.", retryable=False)
        body = json.dumps(event, separators=(",", ":"), ensure_ascii=False).encode()
        return await _send_webhook(http, settings, endpoint, d, body)
    integration = await session.get(Integration, d.integration_id)
    if integration is None or integration.status == "disconnected":
        raise _Failed("The integration is disconnected.", retryable=False)
    try:
        await CONNECTORS[integration.kind](Job(session, http, settings, integration, d, event, at))
    except ConnectorError as e:
        if e.reconnect:
            integration.status = "error"
            integration.last_error = str(e)[:500]
        raise _Failed(str(e), e.status, retryable=e.retryable) from e
    except httpx.HTTPError as e:
        raise _Failed(f"Could not be reached ({type(e).__name__}).") from e
    integration.status = "connected"
    integration.last_error = None
    integration.last_delivery_at = at
    return None


async def _dequeue(session: AsyncSession, delivery_id: uuid.UUID) -> None:
    await session.execute(delete(DeliveryQueue).where(DeliveryQueue.delivery_id == delivery_id))


async def deliver(
    session: AsyncSession,
    settings: ApiSettings,
    http: httpx.AsyncClient,
    delivery_id: uuid.UUID,
    now: datetime | None = None,
) -> str:
    """Send one delivery in the session's tenant. Returns its new status. Commits."""
    at = now or datetime.now(UTC)
    d = await session.get(OutboundDelivery, delivery_id, with_for_update=True)
    if d is None or d.status in ("succeeded", "failed"):
        await _dequeue(session, delivery_id)
        await session.commit()
        return d.status if d else "missing"
    if d.next_attempt_at is not None and d.next_attempt_at > at:
        # A second copy of the job (the sweep sends one each time its lease ends, also while the
        # worker is busy): the next try has its own time.
        await session.execute(
            update(DeliveryQueue)
            .where(DeliveryQueue.delivery_id == d.id)
            .values(due_at=d.next_attempt_at)
        )
        await session.commit()
        return d.status
    d.attempts += 1
    started = time.monotonic()
    skipped: str | None = None
    status: int | None = None
    try:
        try:
            status = await _attempt(session, settings, http, d, at)
        except Skipped as e:  # done, with nothing sent; the log shows why
            skipped = f"Not sent: {e}"
    except _Failed as e:
        d.last_status_code = e.status
        d.last_error = str(e)[:500]
        if e.retryable and d.attempts < settings.webhook_max_attempts:
            d.status = "retrying"
            d.next_attempt_at = at + timedelta(seconds=backoff_s(d.attempts))
            await session.execute(
                update(DeliveryQueue)
                .where(DeliveryQueue.delivery_id == d.id)
                .values(due_at=d.next_attempt_at)
            )
        else:
            d.status = "failed"
            d.next_attempt_at = None
            await _dequeue(session, d.id)
    else:
        d.status = "succeeded"
        d.last_status_code = status
        d.last_error = skipped
        d.delivered_at = at
        d.next_attempt_at = None
        await _dequeue(session, d.id)
    d.response_ms = int((time.monotonic() - started) * 1000)
    await session.commit()
    return d.status
