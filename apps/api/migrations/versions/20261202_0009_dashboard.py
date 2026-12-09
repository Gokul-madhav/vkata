"""Dashboard and analytics (Phase 8): follow-up work management, call history indexes.

- `followup_tasks`: assignee, due date, priority, notes, scheduled callback (time + the call).
- Indexes for the call history filters (date range, agent version) and analytics joins.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    t = "followup_tasks"
    op.add_column(
        t,
        sa.Column(
            "assigned_to",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_followup_tasks_assigned_to_users"
            ),
        ),
    )
    op.add_column(t, sa.Column("due_at", sa.DateTime(timezone=True)))
    op.add_column(t, sa.Column("priority", sa.String(10), nullable=False, server_default="normal"))
    op.add_column(t, sa.Column("notes", sa.Text(), nullable=False, server_default=""))
    op.add_column(t, sa.Column("callback_at", sa.DateTime(timezone=True)))
    op.add_column(
        t,
        sa.Column(
            "callback_call_id",
            sa.Uuid(),
            sa.ForeignKey(
                "calls.id", ondelete="SET NULL", name="fk_followup_tasks_callback_call_id_calls"
            ),
        ),
    )
    op.create_check_constraint(
        op.f("ck_followup_tasks_priority"), t, "priority IN ('low','normal','high')"
    )
    op.create_index("ix_followup_tasks_org_due", t, ["organization_id", "status", "due_at"])
    op.create_index("ix_calls_org_queued", "calls", ["organization_id", "queued_at"])
    op.create_index("ix_calls_org_agent_version", "calls", ["organization_id", "agent_version_id"])


def downgrade() -> None:
    op.drop_index("ix_calls_org_agent_version", "calls")
    op.drop_index("ix_calls_org_queued", "calls")
    op.drop_index("ix_followup_tasks_org_due", "followup_tasks")
    op.drop_constraint(op.f("ck_followup_tasks_priority"), "followup_tasks", type_="check")
    for col in ("callback_call_id", "callback_at", "notes", "priority", "due_at", "assigned_to"):
        op.drop_column("followup_tasks", col)
