"""Why the platform admin rejected a business's documents or number, and when the platform
admins were told that documents wait for them (one email per review round).

Revision ID: 0025
Revises: 0024
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("org_compliance_profiles", sa.Column("kyc_reject_reason", sa.String(300)))
    op.add_column(
        "org_compliance_profiles", sa.Column("admins_told_at", sa.DateTime(timezone=True))
    )
    op.add_column("phone_numbers", sa.Column("reject_reason", sa.String(300)))


def downgrade() -> None:
    op.drop_column("phone_numbers", "reject_reason")
    op.drop_column("org_compliance_profiles", "admins_told_at")
    op.drop_column("org_compliance_profiles", "kyc_reject_reason")
