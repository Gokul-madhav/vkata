"""What the voice-engine reports about a live call (Phase 6, migration 0006).

- `call_transcript_segments`: one row per spoken turn (caller or agent), in order. The text is
  personal data: it is only ever stored here, never logged, and erased with the contact.
- `call_turn_metrics`: per-turn latency, end of caller speech -> first agent audio.
- `usage_records`: metered quantities per call (STT seconds, LLM tokens, TTS characters).
- `followup_tasks`: work for a person that came out of a call (send details, a slot request that
  no calendar can book yet, a human callback after a failed transfer).

The voice-engine posts in batches and may repeat a post after a timeout, so each table has a
natural key and inserts are `ON CONFLICT DO NOTHING`.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

SPEAKERS = ("caller", "agent")
FOLLOWUP_KINDS = ("send_information", "book_slot", "human_callback", "callback")
FOLLOWUP_STATUSES = ("open", "done", "cancelled")
FOLLOWUP_PRIORITIES = ("low", "normal", "high")
USAGE_METRICS = (
    "call_seconds",
    "stt_audio_seconds",
    "llm_input_tokens",
    "llm_output_tokens",
    "llm_cache_read_tokens",
    "tts_characters",
)


class TranscriptSegment(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "call_transcript_segments"
    __table_args__ = (
        Index("uq_call_transcript_segments_seq", "call_id", "seq", unique=True),
        CheckConstraint("speaker IN ('caller','agent')", name="speaker"),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(10), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(10))
    # Milliseconds from the start of the audio stream.
    start_ms: Mapped[int | None] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    interrupted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sql_text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TurnMetric(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "call_turn_metrics"
    __table_args__ = (Index("uq_call_turn_metrics_turn", "call_id", "turn_no", unique=True),)

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    turn_no: Mapped[int] = mapped_column(Integer, nullable=False)  # 0 = the opening
    vad_stop_ms: Mapped[int | None] = mapped_column(Integer)
    stt_final_ms: Mapped[int | None] = mapped_column(Integer)
    turn_detect_ms: Mapped[int | None] = mapped_column(Integer)
    llm_first_token_ms: Mapped[int | None] = mapped_column(Integer)
    tts_first_byte_ms: Mapped[int | None] = mapped_column(Integer)
    total_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class UsageRecord(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        Index(
            "uq_usage_records_call_metric",
            "call_id",
            "metric",
            unique=True,
            postgresql_where=sql_text("call_id IS NOT NULL"),
        ),
        Index("ix_usage_records_org_date", "organization_id", "usage_date", "metric"),
    )

    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"))
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    # Which vendor/model produced it (cost is attached in Phase 9).
    source: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FollowUpTask(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "followup_tasks"
    __table_args__ = (
        Index("ix_followup_tasks_org_status", "organization_id", "status", "created_at"),
        Index("ix_followup_tasks_call", "organization_id", "call_id"),
        CheckConstraint(
            "kind IN ('send_information','book_slot','human_callback','callback')", name="kind"
        ),
        CheckConstraint("status IN ('open','done','cancelled')", name="status"),
        CheckConstraint("priority IN ('low','normal','high')", name="priority"),
        Index("ix_followup_tasks_org_due", "organization_id", "status", "due_at"),
    )

    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contacts.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    # What the caller asked for, in the agent's words (personal data; erased with the contact).
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # book_slot: the time the caller asked for, as said ("tomorrow 5 pm"); not parsed.
    requested_time: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="voice_agent")
    # Phase 8: work management.
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    priority: Mapped[str] = mapped_column(
        String(10), nullable=False, default="normal", server_default="normal"
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    # A scheduled callback: when, and the queued campaign call that will make it.
    callback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    callback_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("calls.id", ondelete="SET NULL")
    )
