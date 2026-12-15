"""Instant leads page: owner's logo and photos (instant_setups.media).

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("instant_setups", sa.Column("media", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("instant_setups", "media")
