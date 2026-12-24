"""Calls (one row per dial attempt), their append-only state history (migration 0004), the
provider webhook log and recordings (migration 0005)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

ACTIVE_STATUSES = ("queued", "validating", "initiating", "ringing", "answered", "in_progress")
IN_FLIGHT_STATUSES = ACTIVE_STATUSES[1:]  # past the queue: being dialled or connected
_ACTIVE_SQL = "status IN ('queued','validating','initiating','ringing','answered','in_progress')"
_IN_FLIGHT_SQL = "status IN ('validating','initiating','ringing','answered','in_progress')"


class Call(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "calls"
    __table_args__ = (
        # A job never has two calls in flight, even if every lock elsewhere fails.
        Index(
            "uq_calls_active_per_job",
            "campaign_contact_id",
            unique=True,
            postgresql_where=text(_ACTIVE_SQL),
        ),
        # A number is never dialled twice at once by the same org, across campaigns. Queued
        # calls are excluded: one contact may wait in several campaigns.
        Index(
            "uq_calls_in_flight_per_phone",
            "organization_id",
            "to_e164",
            unique=True,
            postgresql_where=text(f"{_IN_FLIGHT_SQL} AND to_e164 IS NOT NULL"),
        ),
        Index(
            "uq_calls_provider_call",
            "provider",
            "provider_call_id",
            unique=True,
            postgresql_where=text("provider_call_id IS NOT NULL"),
        ),
        Index("ix_calls_org_created", "organization_id", "created_at"),
        Index("ix_calls_org_queued", "organization_id", "queued_at"),
        Index("ix_calls_org_agent_version", "organization_id", "agent_version_id"),
        Index("ix_calls_campaign_status", "organization_id", "campaign_id", "status"),
        Index("ix_calls_status_updated", "status", "updated_at"),
    )

    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaigns.id", ondelete="SET NULL")
    )
    campaign_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaign_contacts.id", ondelete="SET NULL")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    agent_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_versions.id", ondelete="RESTRICT"), nullable=False
    )
    phone_number_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("phone_numbers.id", ondelete="SET NULL")
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    direction: Mapped[str] = mapped_column(String(10), nullable=False, default="outbound")
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_call_id: Mapped[str | None] = mapped_column(String(100))
    from_e164: Mapped[str | None] = mapped_column(String(20))
    to_e164: Mapped[str | None] = mapped_column(String(20))  # NULL once the contact is erased
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    outcome: Mapped[str | None] = mapped_column(String(30))
    # call:{campaign_contact_id}:{attempt_no}; a redelivered task can never dial twice.
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    blocked_reasons: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_s: Mapped[int | None] = mapped_column(Integer)
    hangup_cause: Mapped[str | None] = mapped_column(String(60))
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # ---- Phase 5 (migration 0005) ----
    provider_request_id: Mapped[str | None] = mapped_column(String(100))  # Plivo RequestUUID
    # Seconds of credit held while the call runs (billing.reserve_call); also its time limit.
    reserved_s: Mapped[int | None] = mapped_column(Integer)
    billed_duration_s: Mapped[int | None] = mapped_column(Integer)
    cost_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 5))
    cost_currency: Mapped[str | None] = mapped_column(String(3))
    hangup_source: Mapped[str | None] = mapped_column(String(30))
    stream_id: Mapped[str | None] = mapped_column(String(100))
    last_provider_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ---- Phase 6 (migration 0006) ----
    end_reason: Mapped[str | None] = mapped_column(String(30))  # reported by the voice-engine


class CallEvent(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Every status change, written in the same transaction as `calls.status`. Never updated."""

    __tablename__ = "call_events"
    __table_args__ = (Index("ix_call_events_call", "call_id", "occurred_at"),)

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # dispatcher|provider|api|...
    reason: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    ignored: Mapped[bool] = mapped_column(default=False, nullable=False)  # out-of-order event
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


PHONE_KEYS = ("From", "To", "from", "to")  # the phone numbers in a provider's callback


class CallWebhookEvent(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Every provider callback we could attribute to a call, raw. Only processing bookkeeping
    (and the call link) may change afterwards (column grant)."""

    __tablename__ = "call_webhook_events"
    __table_args__ = (
        Index("uq_call_webhook_events_dedupe", "provider", "dedupe_key", unique=True),
        Index("ix_call_webhook_events_call", "organization_id", "call_id"),
        CheckConstraint(
            "event_type IN ('answer','ring','hangup','recording','stream')", name="event_type"
        ),
    )

    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    provider_call_id: Mapped[str | None] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    signature_valid: Mapped[bool] = mapped_column(nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    process_error: Mapped[str | None] = mapped_column(String(300))
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class Recording(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """A provider recording and our copy of it in S3.

    status: recording (started, file not final) -> pending (callback received, copy due)
    -> stored | failed; deleted after erasure."""

    __tablename__ = "recordings"
    __table_args__ = (
        Index("uq_recordings_provider_recording", "provider", "provider_recording_id", unique=True),
        Index("ix_recordings_call", "organization_id", "call_id"),
        CheckConstraint(
            "status IN ('recording','pending','stored','failed','deleted')", name="status"
        ),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_recording_id: Mapped[str] = mapped_column(String(100), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    s3_key: Mapped[str | None] = mapped_column(String(500))
    file_format: Mapped[str] = mapped_column(
        String(10), nullable=False, default="mp3", server_default=text("'mp3'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="recording", server_default=text("'recording'")
    )
    duration_s: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    stored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # `deleted` and still empty: our file or the phone company's copy waits to be deleted.
    files_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestNumber(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """A phone an org may place test calls to (migration 0007).

    Added in the app by a manager who confirms the person agreed to receive test calls from
    an AI agent. Test calls to these numbers need no consent tick each time; instant leads
    and list campaigns don't use this list."""

    __tablename__ = "test_numbers"
    __table_args__ = (Index("uq_test_numbers_org_e164", "organization_id", "e164", unique=True),)

    e164: Mapped[str] = mapped_column(String(20), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    consent_note: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
