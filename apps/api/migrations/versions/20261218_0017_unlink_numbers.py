"""Unlink calling numbers: the app may delete a phone number; campaigns let go of it.

A removed number frees its e164 for another business. Calls keep `from_e164` (their
`phone_number_id` was already SET NULL); past campaigns now get NULL instead of blocking.
Running campaigns and live calls are refused in the api before the delete.

Revision ID: 0017
Revises: 0016
"""

from __future__ import annotations

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"
FK = "fk_campaigns_phone_number_id_phone_numbers"


def _campaign_fk(on_delete: str) -> None:
    op.execute(f"ALTER TABLE campaigns DROP CONSTRAINT IF EXISTS {FK}")
    op.execute(
        f"ALTER TABLE campaigns ADD CONSTRAINT {FK} FOREIGN KEY (phone_number_id) "
        f"REFERENCES phone_numbers(id) ON DELETE {on_delete}"
    )


def upgrade() -> None:
    op.execute(f"GRANT DELETE ON phone_numbers TO {APP_ROLE}")
    _campaign_fk("SET NULL")


def downgrade() -> None:
    _campaign_fk("RESTRICT")
    op.execute(f"REVOKE DELETE ON phone_numbers FROM {APP_ROLE}")
