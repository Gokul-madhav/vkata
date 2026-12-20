"""Calendar bookings: made by the voice agent during a call, or by a person in the app.

A `blocked` row is time the business is not available (holiday, lunch): nothing can be booked
over it. Opening hours live in `organizations.settings["calendar"]` (see service.py).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin


class Appointment(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        Index("ix_appointments_org_starts", "organization_id", "starts_at"),
        Index("ix_appointments_call", "organization_id", "call_id"),
        CheckConstraint("kind IN ('appointment','blocked')", name="kind"),
        CheckConstraint("status IN ('booked','completed','no_show','cancelled')", name="status"),
        CheckConstraint("source IN ('voice_agent','manual')", name="source"),
        CheckConstraint("ends_at > starts_at", name="times"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="appointment")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="booked")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Who and why: personal data, erased with the contact.
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    phone_e164: Mapped[str | None] = mapped_column(String(20))
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
