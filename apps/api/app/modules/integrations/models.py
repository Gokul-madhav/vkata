"""Outbound webhooks, connected apps and the delivery log (Phase 9, migration 0010)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

EVENT_TYPES = (
    "call.completed",
    "call.analyzed",
    "call.missed",
    "lead.interested",
    "followup.created",
    "information.requested",
    "appointment.booked",
    "appointment.updated",
)
DELIVERY_STATUSES = ("pending", "retrying", "succeeded", "failed")


class WebhookEndpoint(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "webhook_endpoints"

    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    events: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    # Fernet-encrypted signing secret (app/core/crypto.py); shown once, at creation/rotation.
    secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    secret_hint: Mapped[str] = mapped_column(String(12), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class Integration(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "integrations"
    __table_args__ = (
        Index("uq_integrations_org_kind", "organization_id", "kind", unique=True),
        CheckConstraint("status IN ('connected','error','disconnected')", name="status"),
    )

    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # Fernet-encrypted OAuth tokens. Never leaves the server.
    credentials_encrypted: Mapped[str | None] = mapped_column(Text)
    account_email: Mapped[str | None] = mapped_column(String(320))
    events: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connected_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class OutboundDelivery(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """One event to one target. `payload` holds ids only; the body is built when it is sent,
    so an erased contact is never sent later and nothing personal sits in the log."""

    __tablename__ = "outbound_deliveries"
    __table_args__ = (
        Index("ix_outbound_deliveries_org_created", "organization_id", "created_at"),
        CheckConstraint("status IN ('pending','retrying','succeeded','failed')", name="status"),
        CheckConstraint("(endpoint_id IS NULL) <> (integration_id IS NULL)", name="one_target"),
    )

    endpoint_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("webhook_endpoints.id", ondelete="CASCADE")
    )
    integration_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("integrations.id", ondelete="CASCADE")
    )
    event_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(String(500))
    response_ms: Mapped[int | None] = mapped_column(Integer)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replay_of: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("outbound_deliveries.id", ondelete="SET NULL")
    )


class DeliveryQueue(Base):
    """Global (no RLS, ids only): which deliveries are due. The worker claims rows with
    SKIP LOCKED, then works inside the delivery's tenant."""

    __tablename__ = "delivery_queue"
    __table_args__ = (Index("ix_delivery_queue_due", "due_at"),)

    delivery_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outbound_deliveries.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
