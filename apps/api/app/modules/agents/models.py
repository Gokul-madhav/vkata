"""Agents and their immutable published versions (docs/data-model.md, migration 0003)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin


class Agent(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "agents"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    draft_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # Bumped on every draft save; PATCH may send the revision it edited (409 on mismatch).
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_versions.id", ondelete="SET NULL", use_alter=True)
    )
    # draft_revision at the last publish; differs from draft_revision = unpublished changes.
    published_revision: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentVersion(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Never updated (DB trigger + no UPDATE grant). Calls and campaigns point here."""

    __tablename__ = "agent_versions"
    __table_args__ = (UniqueConstraint("agent_id", "version_no"),)

    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_template_version: Mapped[str] = mapped_column(String(40), nullable=False)
    # Typed copies of the fields reports and campaigns filter on.
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), nullable=False)
    stt_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    stt_model: Mapped[str] = mapped_column(String(80), nullable=False)
    llm_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    llm_model: Mapped[str] = mapped_column(String(80), nullable=False)
    tts_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    tts_model: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
