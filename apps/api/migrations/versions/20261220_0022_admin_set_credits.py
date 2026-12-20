"""The platform admin can set a business's credits left: the difference may be below 0.

Revision ID: 0022
Revises: 0021
"""

from __future__ import annotations

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

CHECK = "ck_credit_purchases_ck_credit_purchases_positive"


def _check(credits: str) -> None:
    op.execute(f"ALTER TABLE credit_purchases DROP CONSTRAINT IF EXISTS {CHECK}")
    op.execute(
        f"ALTER TABLE credit_purchases ADD CONSTRAINT {CHECK} CHECK (amount_paise >= 0 AND "
        f"((kind = 'credits' AND {credits}) OR (kind <> 'credits' AND credits = 0 AND days > 0)))"
    )


def upgrade() -> None:
    _check("(credits > 0 OR (pack = 'admin_set' AND credits < 0 AND amount_paise = 0))")


def downgrade() -> None:
    op.execute("DELETE FROM credit_purchases WHERE credits < 0")
    _check("credits > 0")
