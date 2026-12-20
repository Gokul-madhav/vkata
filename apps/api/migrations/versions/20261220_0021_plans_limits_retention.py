"""Free plan (1 agent, 10 credits), paid plans by the month, credit holds, 15-day recordings.

- plan "trial" becomes "Free": 10 credits a month and 1 agent.
- `subscriptions.paid_until`: a plan bought with Razorpay ends then (NULL = no end: the free plan,
  or a plan given by the platform admin). `free_credits`: false = this business gets no free
  credits (its owner already had them with another business).
- `users.free_trial_used_at`: when the user got the free credits.
- `organizations.max_agents`: the platform admin's own agent limit for one business (NULL = plan).
- `calls.reserved_s`: seconds of credit held for a call while it runs.
- Recordings are kept 15 days.

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("paid_until", sa.DateTime(timezone=True)))
    op.add_column(
        "subscriptions",
        sa.Column("free_credits", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("users", sa.Column("free_trial_used_at", sa.DateTime(timezone=True)))
    op.add_column("organizations", sa.Column("max_agents", sa.Integer()))
    op.add_column("calls", sa.Column("reserved_s", sa.Integer()))
    op.execute(
        "UPDATE users SET free_trial_used_at = now() WHERE id IN "
        "(SELECT user_id FROM organization_members WHERE role = 'owner')"
    )
    op.execute(
        "UPDATE plans SET name = 'Free', minutes_per_month = 10, max_agents = 1 "
        "WHERE code = 'trial'"
    )
    op.alter_column("organizations", "recording_retention_days", server_default="15")
    op.execute("UPDATE organizations SET recording_retention_days = 15")


def downgrade() -> None:
    op.execute("UPDATE organizations SET recording_retention_days = 90")
    op.alter_column("organizations", "recording_retention_days", server_default="90")
    op.execute(
        "UPDATE plans SET name = 'Trial', minutes_per_month = 100, max_agents = 2 "
        "WHERE code = 'trial'"
    )
    op.drop_column("calls", "reserved_s")
    op.drop_column("organizations", "max_agents")
    op.drop_column("users", "free_trial_used_at")
    op.drop_column("subscriptions", "free_credits")
    op.drop_column("subscriptions", "paid_until")
