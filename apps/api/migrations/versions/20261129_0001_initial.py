"""Initial (empty) migration: establishes the Alembic baseline.

Extensions (pgcrypto for gen_random_uuid on older Postgres, vector for pgvector) are created
here so every environment, including AWS RDS later, gets them through migrations rather than
a Docker init script. Business tables arrive in Phase 2.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    # Extensions are left in place: dropping them could destroy data owned by other schemas.
    pass
