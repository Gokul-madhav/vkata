"""Org compliance profile and calling numbers (compliance.md sections A to D, migration 0004)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Time, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin


class OrgComplianceProfile(Base):
    """One row per organization. Missing row = nothing declared: the gate fails closed."""

    __tablename__ = "org_compliance_profiles"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    # not_started | submitted | approved | rejected (Plivo KYC, compliance.md A2)
    kyc_status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_started")
    kyc_document_type: Mapped[str | None] = mapped_column(String(20))  # gst | cin | udyam
    kyc_reference: Mapped[str | None] = mapped_column(String(100))
    # Why the platform admin rejected them (shown to the business); empty when not rejected.
    kyc_reject_reason: Mapped[str | None] = mapped_column(String(300))
    # The platform admins got an email that these documents wait; cleared by their answer.
    admins_told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # TCCCPR reg. 4 (3rd Amendment): A2P use declared to the OAP with the CLI ranges.
    a2p_declaration_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_declared"
    )  # not_declared | confirmed
    a2p_declared_at: Mapped[date | None] = mapped_column(Date)
    a2p_declaration_ref: Mapped[str | None] = mapped_column(String(200))
    dlt_pe_id: Mapped[str | None] = mapped_column(String(40))
    dlt_tm_id: Mapped[str | None] = mapped_column(String(40))
    is_bfsi: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bfsi_regulator: Mapped[str | None] = mapped_column(String(10))  # rbi | irdai | sebi | pfrda
    # Optional org-wide narrowing of the platform calling window (contact's local time).
    calling_window_start: Mapped[time | None] = mapped_column(Time)
    calling_window_end: Mapped[time | None] = mapped_column(Time)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PhoneNumber(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    """A calling number (CLI) the org may call from. The series decides allowed categories."""

    __tablename__ = "phone_numbers"

    e164: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    provider: Mapped[str] = mapped_column(String(20), nullable=False)  # plivo | fake
    series: Mapped[str] = mapped_column(String(10), nullable=False)  # 140|1600|1601|landline|other
    # not_required (landline) | pending | approved | rejected
    dlt_header_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    # Why the platform admin rejected it (shown to the business); empty when not rejected.
    reject_reason: Mapped[str | None] = mapped_column(String(300))
    # Listed in the org's A2P declaration (CLI ranges) to the OAP.
    a2p_declared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # The agent that answers incoming calls to this number (modules/inbound); NULL = none.
    inbound_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), index=True
    )
