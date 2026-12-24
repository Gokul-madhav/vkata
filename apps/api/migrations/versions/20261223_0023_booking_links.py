"""Booking link: a public page where customers book a free time themselves.

- `booking_links` (global, ids only): the public address -> organization, one per business.
  A visitor has no login, so this is how the page finds the tenant (as `instant_routes` does).
- `appointments.source` may be `booking_page`.

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"


def _source(values: str) -> None:
    # Found by its rule, not its name: the naming convention may have prefixed it.
    op.execute(
        "DO $$ DECLARE c text; BEGIN "
        "SELECT conname INTO c FROM pg_constraint WHERE conrelid = 'appointments'::regclass "
        "AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%voice_agent%'; "
        "EXECUTE format('ALTER TABLE appointments DROP CONSTRAINT %I', c); "
        f"EXECUTE format('ALTER TABLE appointments ADD CONSTRAINT %I CHECK (source IN ({values}))',"
        " c); END $$"
    )


def upgrade() -> None:
    op.create_table(
        "booking_links",
        sa.Column("key", sa.String(48), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON booking_links TO {APP_ROLE}")
    _source("''voice_agent'',''manual'',''booking_page''")


def downgrade() -> None:
    op.execute("UPDATE appointments SET source = 'manual' WHERE source = 'booking_page'")
    _source("''voice_agent'',''manual''")
    op.drop_table("booking_links")
