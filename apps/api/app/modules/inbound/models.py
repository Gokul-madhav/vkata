"""Incoming calls (migration 0012): the global route from a dialled number to its tenant."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class InboundRoute(Base):
    """Global, ids only: our number (E.164) -> organization and phone number. Kept in step
    with `phone_numbers.inbound_agent_id` by modules/inbound/service.py."""

    __tablename__ = "inbound_routes"

    e164: Mapped[str] = mapped_column(String(20), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    phone_number_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("phone_numbers.id", ondelete="CASCADE"), index=True, nullable=False
    )
