"""Razorpay refunds: how much of a purchase was paid back, and the credits taken back for it.

- `credit_purchases.refunded_paise` / `refunded_at`: the total paid back so far.
- A full refund of a credit pack adds one row (pack `refund`) with the unused credits below 0.

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

CHECK = "ck_credit_purchases_ck_credit_purchases_positive"


def _check(below_zero: str) -> None:
    op.execute(f"ALTER TABLE credit_purchases DROP CONSTRAINT IF EXISTS {CHECK}")
    op.execute(
        f"ALTER TABLE credit_purchases ADD CONSTRAINT {CHECK} CHECK (amount_paise >= 0 AND "
        f"((kind = 'credits' AND (credits > 0 OR ({below_zero} AND credits < 0 "
        "AND amount_paise = 0))) OR (kind <> 'credits' AND credits = 0 AND days > 0)))"
    )


def upgrade() -> None:
    op.add_column(
        "credit_purchases",
        sa.Column("refunded_paise", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("credit_purchases", sa.Column("refunded_at", sa.DateTime(timezone=True)))
    _check("pack IN ('admin_set','refund')")


def downgrade() -> None:
    op.execute("DELETE FROM credit_purchases WHERE pack = 'refund'")
    _check("pack = 'admin_set'")
    op.drop_column("credit_purchases", "refunded_at")
    op.drop_column("credit_purchases", "refunded_paise")
