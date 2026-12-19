"""Platform admin: plans editable by the app, saved credit packs, free credit grants.

- `plans`: the app may now INSERT/UPDATE (only the platform admin's endpoints do; never DELETE,
  subscriptions point at plans).
- `credit_packs` (global, no tenant data): the packs on sale. Empty = the CREDIT_PACKS setting.
- `credit_purchases.amount_paise` may be 0: a free grant by the platform admin is a "paid"
  purchase of 0 paise, so it adds to the period's credits like a bought pack.

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"


def upgrade() -> None:
    op.execute(f"GRANT INSERT, UPDATE ON plans TO {APP_ROLE}")
    op.create_table(
        "credit_packs",
        sa.Column("code", sa.String(20), primary_key=True),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("rupees", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("credits > 0 AND rupees > 0", name="ck_credit_packs_positive"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON credit_packs TO {APP_ROLE}")
    _set_positive_check(">=")


def downgrade() -> None:
    op.execute("DELETE FROM credit_purchases WHERE amount_paise = 0")
    _set_positive_check(">")
    op.execute("DROP TABLE IF EXISTS credit_packs")
    op.execute(f"REVOKE INSERT, UPDATE ON plans FROM {APP_ROLE}")


def _set_positive_check(op_sign: str) -> None:
    name = "ck_credit_purchases_ck_credit_purchases_positive"  # the naming convention's name
    op.execute(f"ALTER TABLE credit_purchases DROP CONSTRAINT IF EXISTS {name}")
    op.execute(
        f"ALTER TABLE credit_purchases ADD CONSTRAINT {name} "
        f"CHECK (credits > 0 AND amount_paise {op_sign} 0)"
    )
