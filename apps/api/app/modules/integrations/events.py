"""Outbound events (Phase 9): an outbox written in the same transaction as the change.

`emit` adds one `outbound_deliveries` row per matching target (active webhook endpoints and
connected integrations subscribed to the event) plus a `delivery_queue` row. If the business
transaction rolls back, no event exists; if it commits, the worker is sure to deliver it.

The stored payload is ids only (`refs`). The body is built when it is sent (payloads.py), so
the log holds no personal data and an erased contact is never sent afterwards.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.integrations.models import (
    DeliveryQueue,
    Integration,
    OutboundDelivery,
    WebhookEndpoint,
)

TEST_EVENT = "webhook.test"


async def _queue(
    session: AsyncSession,
    org_id: uuid.UUID,
    *,
    event_id: uuid.UUID,
    event_type: str,
    refs: dict[str, Any],
    at: datetime,
    endpoint_id: uuid.UUID | None = None,
    integration_id: uuid.UUID | None = None,
    replay_of: uuid.UUID | None = None,
) -> OutboundDelivery:
    d = OutboundDelivery(
        id=uuid.uuid4(),
        organization_id=org_id,
        endpoint_id=endpoint_id,
        integration_id=integration_id,
        event_id=event_id,
        event_type=event_type,
        payload=refs,
        status="pending",
        attempts=0,
        next_attempt_at=at,
        replay_of=replay_of,
    )
    session.add(d)
    await session.flush()  # the queue row references it (no ORM relationship to order them)
    session.add(DeliveryQueue(delivery_id=d.id, organization_id=org_id, due_at=at))
    return d


async def emit(
    session: AsyncSession,
    org_id: uuid.UUID,
    event_type: str,
    refs: dict[str, Any],
    *,
    now: datetime | None = None,
) -> int:
    """Queue `event_type` for every subscribed target of the org. Returns how many."""
    at = now or datetime.now(UTC)
    endpoints = (
        await session.execute(
            select(WebhookEndpoint.id).where(
                WebhookEndpoint.organization_id == org_id,
                WebhookEndpoint.active.is_(True),
                WebhookEndpoint.events.contains([event_type]),
            )
        )
    ).scalars()
    integrations = (
        await session.execute(
            select(Integration.id).where(
                Integration.organization_id == org_id,
                Integration.status.in_(("connected", "error")),
                Integration.events.contains([event_type]),
            )
        )
    ).scalars()
    event_id = uuid.uuid4()
    n = 0
    for eid in endpoints:
        await _queue(session, org_id, event_id=event_id, event_type=event_type, refs=refs, at=at,
               endpoint_id=eid)  # fmt: skip
        n += 1
    for iid in integrations:
        await _queue(session, org_id, event_id=event_id, event_type=event_type, refs=refs, at=at,
               integration_id=iid)  # fmt: skip
        n += 1
    if n:
        await session.flush()
    return n


async def replay(session: AsyncSession, old: OutboundDelivery, now: datetime) -> OutboundDelivery:
    """A new delivery of the same event to the same target (same event id: receivers can
    de-duplicate on it)."""
    return await _queue(
        session,
        old.organization_id,
        event_id=old.event_id,
        event_type=old.event_type,
        refs=old.payload,
        at=now,
        endpoint_id=old.endpoint_id,
        integration_id=old.integration_id,
        replay_of=old.id,
    )


async def test_event(
    session: AsyncSession, endpoint: WebhookEndpoint, now: datetime
) -> OutboundDelivery:
    return await _queue(
        session,
        endpoint.organization_id,
        event_id=uuid.uuid4(),
        event_type=TEST_EVENT,
        refs={},
        at=now,
        endpoint_id=endpoint.id,
    )
