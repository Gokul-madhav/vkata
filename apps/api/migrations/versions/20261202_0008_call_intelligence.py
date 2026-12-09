"""Call intelligence (Phase 7): analysis per call, human corrections, the analysis queue.

- `call_analytics`: one row per call; AI result (jsonb, untouched) + displayed values.
- `call_analytics_corrections`: append-only for the app (SELECT, INSERT).
- `analysis_queue`: global (no RLS), ids only, like dispatch_registry.
- `followup_tasks.kind` gains `callback` (created by the follow-up rules).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TENANT_TABLES = ("call_analytics", "call_analytics_corrections")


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
    t = "call_analytics"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "call_id", "calls", "CASCADE", nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column(
            "result",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("outcome", sa.String(30)),
        sa.Column("buying_intent", sa.String(10)),
        sa.Column("sentiment", sa.String(10)),
        sa.Column("satisfaction_score", sa.Integer()),
        sa.Column("engagement", sa.String(10)),
        sa.Column("qualification", sa.String(20)),
        sa.Column("next_action", sa.String(30)),
        sa.Column("summary", sa.Text()),
        sa.Column("model", sa.String(60)),
        sa.Column("prompt_version", sa.String(40)),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(300)),
        sa.Column("analysed_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status IN ('pending','done','failed')", name=op.f("ck_call_analytics_status")
        ),
        sa.CheckConstraint(
            "source IN ('llm','telephony','rules')", name=op.f("ck_call_analytics_source")
        ),
    )
    op.create_index("ix_call_analytics_organization_id", t, ["organization_id"])
    op.create_index("uq_call_analytics_call", t, ["call_id"], unique=True)
    op.create_index("ix_call_analytics_org_outcome", t, ["organization_id", "outcome"])

    t = "call_analytics_corrections"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "call_analytics_id", "call_analytics", "CASCADE", nullable=False),
        sa.Column("field", sa.String(30), nullable=False),
        sa.Column("ai_value", postgresql.JSONB()),
        sa.Column("corrected_value", postgresql.JSONB()),
        sa.Column("note", sa.String(500), nullable=False),
        _fk(t, "corrected_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
    )
    op.create_index("ix_call_analytics_corrections_organization_id", t, ["organization_id"])
    op.create_index(
        "ix_call_analytics_corrections_analysis", t, ["call_analytics_id", "created_at"]
    )

    t = "analysis_queue"
    op.create_table(
        t,
        sa.Column(
            "call_id",
            sa.Uuid(),
            sa.ForeignKey("calls.id", ondelete="CASCADE", name="fk_analysis_queue_call_id_calls"),
            primary_key=True,
        ),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        _ts("created_at"),
    )

    op.drop_constraint(op.f("ck_followup_tasks_kind"), "followup_tasks", type_="check")
    op.create_check_constraint(
        op.f("ck_followup_tasks_kind"),
        "followup_tasks",
        "kind IN ('send_information','book_slot','human_callback','callback')",
    )

    op.execute(f"GRANT SELECT, INSERT, UPDATE ON call_analytics TO {APP_ROLE}")
    # Append-only, except blanking free text on a DPDP erasure.
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE (ai_value, corrected_value, note) "
        f"ON call_analytics_corrections TO {APP_ROLE}"
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON analysis_queue TO {APP_ROLE}")
    # A re-run of the analysis adds its tokens to the call's analysis usage rows.
    op.execute(f"GRANT UPDATE (quantity) ON usage_records TO {APP_ROLE}")
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE (quantity) ON usage_records FROM {APP_ROLE}")
    op.execute("DELETE FROM followup_tasks WHERE kind = 'callback'")
    op.drop_constraint(op.f("ck_followup_tasks_kind"), "followup_tasks", type_="check")
    op.create_check_constraint(
        op.f("ck_followup_tasks_kind"),
        "followup_tasks",
        "kind IN ('send_information','book_slot','human_callback')",
    )
    for table in ("analysis_queue", "call_analytics_corrections", "call_analytics"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
