"""Call intelligence (Phase 7, migration 0008).

- `call_analytics`: one row per call. `result` keeps the AI's original output (with evidence
  quotes and confidence) untouched; the typed columns hold the value shown and filtered on,
  which is the latest human correction if there is one, else the AI value.
- `call_analytics_corrections`: append-only; every human change with the AI value it replaced.
- `analysis_queue`: global (no RLS), ids only. A call that reaches a final status is queued in
  the same transaction (calls/state.py); the beat sweep finds work here, then switches to the
  call's tenant. It is how a tenant-less worker discovers calls to analyse.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

ANALYSIS_STATUSES = ("pending", "done", "failed")
# llm: the analysis model read the transcript. telephony: the call never became a
# conversation (no answer, busy, failed...), so the outcome is a fact, not an estimate.
# rules: answered but nobody spoke; no model call.
ANALYSIS_SOURCES = ("llm", "telephony", "rules")


class CallAnalysis(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "call_analytics"
    __table_args__ = (
        Index("uq_call_analytics_call", "call_id", unique=True),
        Index("ix_call_analytics_org_outcome", "organization_id", "outcome"),
        CheckConstraint("status IN ('pending','done','failed')", name="status"),
        CheckConstraint("source IN ('llm','telephony','rules')", name="source"),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="llm")
    # The AI output as returned and validated (evidence checked against the transcript).
    result: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    # Values shown and filtered on: latest correction, else the AI value.
    outcome: Mapped[str | None] = mapped_column(String(30))
    buying_intent: Mapped[str | None] = mapped_column(String(10))
    sentiment: Mapped[str | None] = mapped_column(String(10))
    satisfaction_score: Mapped[int | None] = mapped_column(Integer)
    engagement: Mapped[str | None] = mapped_column(String(10))
    qualification: Mapped[str | None] = mapped_column(String(20))
    next_action: Mapped[str | None] = mapped_column(String(30))
    summary: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(60))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(String(300))
    analysed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AnalysisCorrection(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """A person's correction of one analysed field. Never updated or deleted by the app."""

    __tablename__ = "call_analytics_corrections"
    __table_args__ = (
        Index("ix_call_analytics_corrections_analysis", "call_analytics_id", "created_at"),
    )

    call_analytics_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("call_analytics.id", ondelete="CASCADE"), nullable=False
    )
    field: Mapped[str] = mapped_column(String(30), nullable=False)
    ai_value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    corrected_value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    corrected_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AnalysisQueue(Base):
    """Calls waiting for analysis. Global (no RLS), ids only."""

    __tablename__ = "analysis_queue"

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    # Not before this time (lets the last transcript batch arrive; also the claim lease).
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
