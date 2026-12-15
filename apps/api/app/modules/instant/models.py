"""Instant leads (migration 0011): per-agent setup, every lead received, and the global route
table that lets a public page or intake URL find its organization."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

MON_TO_SAT = [0, 1, 2, 3, 4, 5]


class InstantSetup(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """One per agent: where its leads come from and how soon / when it calls them."""

    __tablename__ = "instant_setups"
    __table_args__ = (
        UniqueConstraint("agent_id"),
        UniqueConstraint("slug"),
        UniqueConstraint("intake_key"),
        CheckConstraint("source_mode IN ('undecided','page','own_site')", name="source_mode"),
        CheckConstraint("after_hours IN ('call_later','hold','skip')", name="after_hours"),
        CheckConstraint("delay_s BETWEEN 0 AND 86400", name="delay"),
        CheckConstraint("window_start < window_end", name="window"),
    )

    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    # The always-on campaign (kind = instant) the leads' calls belong to; made on first go-live.
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaigns.id", ondelete="SET NULL")
    )
    phone_number_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("phone_numbers.id", ondelete="SET NULL")
    )
    live: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # page = we host a web page with the form; own_site = the owner's site/form posts to us.
    source_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="undecided")
    call_category: Mapped[str] = mapped_column(String(20), nullable=False, default="service")
    delay_s: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    after_hours: Mapped[str] = mapped_column(String(12), nullable=False, default="call_later")
    window_start: Mapped[time] = mapped_column(Time, nullable=False, default=time(10, 0))
    window_end: Mapped[time] = mapped_column(Time, nullable=False, default=time(19, 0))
    weekdays: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger), nullable=False, default=lambda: list(MON_TO_SAT)
    )
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    retry_interval_min: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    slug: Mapped[str] = mapped_column(String(40), nullable=False)
    intake_key: Mapped[str] = mapped_column(String(48), nullable=False)
    page: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    page_built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The owner's logo and photos for the page: {"logo": id | None, "photos": [id, ...]}.
    # Files live in object storage under media.key(setup, id).
    media: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    business_name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    consent_text: Mapped[str] = mapped_column(String(400), nullable=False, default="")


class InstantLead(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """A lead as it arrived, and what was done with it."""

    __tablename__ = "instant_leads"
    __table_args__ = (
        CheckConstraint("source IN ('page','webhook','test')", name="source"),
        CheckConstraint(
            "status IN ('scheduled','held','skipped','waiting','duplicate')", name="status"
        ),
        Index("ix_instant_leads_org_created", "organization_id", "created_at"),
        Index("ix_instant_leads_agent_created", "agent_id", "created_at"),
    )

    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    phone_e164: Mapped[str | None] = mapped_column(String(20))
    fields: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'")
    )
    consent_text: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    # scheduled: a call is queued | held: waits for a person (after hours) | skipped: after
    # hours, "don't call" | waiting: the agent isn't live yet | duplicate: already queued
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    call_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class InstantRoute(Base):
    """Global, ids only: public slug / intake key -> organization and setup."""

    __tablename__ = "instant_routes"
    __table_args__ = (CheckConstraint("kind IN ('page','intake')", name="kind"),)

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    kind: Mapped[str] = mapped_column(String(6), nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    setup_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instant_setups.id", ondelete="CASCADE"), index=True, nullable=False
    )
