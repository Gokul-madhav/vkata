"""Platform settings (global): the Vakta operator picks the speech and AI models for everyone.

Revision ID: 0020
Revises: 0019
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"


def upgrade() -> None:
    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("value", JSONB(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON platform_settings TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS platform_settings")
