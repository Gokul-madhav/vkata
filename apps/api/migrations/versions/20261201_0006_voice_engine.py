"""Voice engine (Phase 6): transcripts, per-turn latency, usage, follow-up tasks.

- `call_transcript_segments`, `call_turn_metrics`: written by the voice-engine through
  /internal/v1/calls/{id}/...; unique (call_id, seq|turn_no) so a repeated batch is a no-op.
- `usage_records`: one row per (call, metric) for calls; org-level rows come with billing.
- `followup_tasks`: created by the in-call tools.
- `calls.end_reason`: why the agent ended the call (completed, opt_out, silence, ...).

All four are tenant tables with RLS forced.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TENANT_TABLES = (
    "call_transcript_segments",
    "call_turn_metrics",
    "usage_records",
    "followup_tasks",
)


def _id() -> sa.Column[object]:
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _ts(name: str) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(table: str, column: str, ref: str, ondelete: str, *, nullable: bool) -> sa.Column[object]:
    return sa.Column(
        column,
        sa.Uuid(),
        sa.ForeignKey(f"{ref}.id", ondelete=ondelete, name=f"fk_{table}_{column}_{ref}"),
        nullable=nullable,
    )


def upgrade() -> None:
    op.add_column("calls", sa.Column("end_reason", sa.String(30)))

    t = "call_transcript_segments"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "call_id", "calls", "CASCADE", nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(10), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("language", sa.String(10)),
        sa.Column("start_ms", sa.Integer()),
        sa.Column("end_ms", sa.Integer()),
        sa.Column("interrupted", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts("created_at"),
        sa.CheckConstraint("speaker IN ('caller','agent')", name="speaker"),
    )
    op.create_index(f"ix_{t}_organization_id", t, ["organization_id"])
    op.create_index("uq_call_transcript_segments_seq", t, ["call_id", "seq"], unique=True)

    t = "call_turn_metrics"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "call_id", "calls", "CASCADE", nullable=False),
        sa.Column("turn_no", sa.Integer(), nullable=False),
        sa.Column("vad_stop_ms", sa.Integer()),
        sa.Column("stt_final_ms", sa.Integer()),
        sa.Column("turn_detect_ms", sa.Integer()),
        sa.Column("llm_first_token_ms", sa.Integer()),
        sa.Column("tts_first_byte_ms", sa.Integer()),
        sa.Column("total_ms", sa.Integer(), nullable=False),
        _ts("created_at"),
    )
    op.create_index(f"ix_{t}_organization_id", t, ["organization_id"])
    op.create_index("uq_call_turn_metrics_turn", t, ["call_id", "turn_no"], unique=True)

    t = "usage_records"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "call_id", "calls", "SET NULL", nullable=True),
        sa.Column("metric", sa.String(40), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 3), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("source", sa.String(80), nullable=False, server_default=""),
        sa.Column("usage_date", sa.Date(), nullable=False),
        _ts("created_at"),
    )
    op.create_index(f"ix_{t}_organization_id", t, ["organization_id"])
    op.create_index(
        "uq_usage_records_call_metric",
        t,
        ["call_id", "metric"],
        unique=True,
        postgresql_where=sa.text("call_id IS NOT NULL"),
    )
    op.create_index("ix_usage_records_org_date", t, ["organization_id", "usage_date", "metric"])

    t = "followup_tasks"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "call_id", "calls", "SET NULL", nullable=True),
        _fk(t, "contact_id", "contacts", "SET NULL", nullable=True),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("details", sa.Text(), nullable=False, server_default=""),
        sa.Column("requested_time", sa.String(200)),
        sa.Column("source", sa.String(30), nullable=False, server_default="voice_agent"),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "kind IN ('send_information','book_slot','human_callback')", name="kind"
        ),
        sa.CheckConstraint("status IN ('open','done','cancelled')", name="status"),
    )
    op.create_index(f"ix_{t}_organization_id", t, ["organization_id"])
    op.create_index("ix_followup_tasks_org_status", t, ["organization_id", "status", "created_at"])
    op.create_index("ix_followup_tasks_call", t, ["organization_id", "call_id"])

    # Transcripts: text may be blanked by erasure (UPDATE), never deleted one by one.
    op.execute(f"GRANT SELECT, INSERT, UPDATE (text) ON call_transcript_segments TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON call_turn_metrics TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON usage_records TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON followup_tasks TO {APP_ROLE}")

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.drop_column("calls", "end_reason")
