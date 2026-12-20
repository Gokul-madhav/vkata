"""Organizations: global table (access is checked through membership, data-model.md 6.6)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Asia/Kolkata", server_default="Asia/Kolkata"
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    recording_retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default="15"
    )
    transcript_retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=180, server_default="180"
    )
    # Plan limit on calls in flight (Phase 9 billing sets it); NULL = ORG_DEFAULT_MAX_CONCURRENT.
    max_concurrent_calls: Mapped[int | None] = mapped_column(Integer)
    # The platform admin's agent limit for this business; NULL = the plan's.
    max_agents: Mapped[int | None] = mapped_column(Integer)
