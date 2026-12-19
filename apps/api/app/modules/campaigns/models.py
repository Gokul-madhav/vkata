"""Campaigns, their durable per-contact jobs, and the two id-only coordination tables the
dispatcher uses across organizations (migration 0004, ADR 0007)."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

ALL_WEEKDAYS = [0, 1, 2, 3, 4, 5, 6]  # Monday = 0


class Campaign(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "campaigns"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # list: calls a contact list. instant: one always-on campaign per agent that new leads join
    # (modules/instant); it never completes on its own.
    kind: Mapped[str] = mapped_column(
        String(10), nullable=False, default="list", server_default="list"
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False
    )
    # Pinned at creation/edit; never follows later publishes (ADR 0006 #1).
    agent_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_versions.id", ondelete="RESTRICT"), nullable=False
    )
    # SET NULL: an unlinked number frees itself from past campaigns (migration 0017).
    phone_number_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("phone_numbers.id", ondelete="SET NULL")
    )
    call_category: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # promotional|service|transactional
    # TRAI preference category (Schedule-II, e.g. "real_estate"); required for promotional.
    content_category: Mapped[str | None] = mapped_column(String(30))
    # Who gets called: {"all": bool, "tags": [..]} (any tag matches). Snapshotted at launch.
    audience: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # draft | scheduled | running | paused | stopping | stopped | completed (call-lifecycle.md 2)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    window_start: Mapped[time] = mapped_column(Time, nullable=False, default=time(10, 0))
    window_end: Mapped[time] = mapped_column(Time, nullable=False, default=time(19, 0))
    weekdays: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger), nullable=False, default=lambda: list(ALL_WEEKDAYS)
    )
    max_concurrent: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    retry_interval_min: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    # Outcomes that earn another attempt: no_answer, busy, failed.
    retry_on: Mapped[list[str]] = mapped_column(
        ARRAY(String(20)), nullable=False, default=lambda: ["no_answer", "busy"]
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    launched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampaignContact(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """The durable job: one per (campaign, contact). Each dial attempt is one `calls` row."""

    __tablename__ = "campaign_contacts"
    __table_args__ = (
        UniqueConstraint("campaign_id", "contact_id"),  # duplicate start creates nothing
        Index("ix_campaign_contacts_due", "campaign_id", "status", "next_attempt_at"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False
    )
    # queued (waits for next_attempt_at) | active (a call in flight) | done | blocked | cancelled
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outcome: Mapped[str | None] = mapped_column(String(30))
    blocked_reasons: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, default=list, server_default=text("'{}'")
    )


class DispatchRegistry(Base):
    """Campaigns the dispatcher should look at. Global (no RLS) and ids only: it is how a
    tenant-less worker finds work, after which it switches to that org's tenant context."""

    __tablename__ = "dispatch_registry"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CallSlot(Base):
    """A leased concurrency slot for one call in flight. Global (no RLS), ids only, so the
    provider-account limit can be counted across organizations. The database is the source of
    truth; acquisition is serialised per provider with an advisory lock."""

    __tablename__ = "call_slots"
    __table_args__ = (
        Index("ix_call_slots_provider", "provider"),
        Index("ix_call_slots_org", "organization_id"),
        Index("ix_call_slots_campaign", "campaign_id"),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
