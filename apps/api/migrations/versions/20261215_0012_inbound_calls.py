"""Incoming calls: a phone number can be answered by an agent.

- `phone_numbers.inbound_agent_id`: the agent that answers calls to this number (NULL = the
  number does not take incoming calls through vkata).
- `inbound_routes` (global, ids only): dialled number -> organization and phone number. Plivo's
  incoming-call request has no login and no signed per-call URL, so this is how it finds the
  tenant; the rest runs in that organization's RLS context (same pattern as
  `dispatch_registry` and `instant_routes`).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"


def upgrade() -> None:
    op.add_column(
        "phone_numbers",
        sa.Column(
            "inbound_agent_id",
            sa.Uuid(),
            sa.ForeignKey(
                "agents.id", ondelete="SET NULL", name="fk_phone_numbers_inbound_agent_id_agents"
            ),
            nullable=True,
        ),
    )
    op.create_index("ix_phone_numbers_inbound_agent_id", "phone_numbers", ["inbound_agent_id"])

    op.create_table(
        "inbound_routes",
        sa.Column("e164", sa.String(20), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column(
            "phone_number_id",
            sa.Uuid(),
            sa.ForeignKey(
                "phone_numbers.id",
                ondelete="CASCADE",
                name="fk_inbound_routes_phone_number_id_phone_numbers",
            ),
            nullable=False,
        ),
    )
    op.create_index("ix_inbound_routes_phone_number_id", "inbound_routes", ["phone_number_id"])
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON inbound_routes TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS inbound_routes")
    op.drop_index("ix_phone_numbers_inbound_agent_id", "phone_numbers")
    op.drop_constraint(
        "fk_phone_numbers_inbound_agent_id_agents", "phone_numbers", type_="foreignkey"
    )
    op.drop_column("phone_numbers", "inbound_agent_id")
