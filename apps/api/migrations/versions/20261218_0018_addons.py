"""Monthly add-ons (first: incoming calls), bought with Razorpay like credits.

- `credit_purchases` gets `kind` ('credits' or 'addon_<code>'), `days`, `starts_at`, `ends_at`.
  An add-on purchase has 0 credits; when paid it covers `days` from the later of now and the
  end of the add-on's current period (paying early adds on).
- `addon_prices` (global): the price and length of each add-on, set in Vakta admin.

Revision ID: 0018
Revises: 0017
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"
CHECK = "ck_credit_purchases_ck_credit_purchases_positive"


def upgrade() -> None:
    op.add_column(
        "credit_purchases",
        sa.Column("kind", sa.String(20), nullable=False, server_default="credits"),
    )
    op.add_column("credit_purchases", sa.Column("days", sa.Integer()))
    op.add_column("credit_purchases", sa.Column("starts_at", sa.DateTime(timezone=True)))
    op.add_column("credit_purchases", sa.Column("ends_at", sa.DateTime(timezone=True)))
    op.execute(f"ALTER TABLE credit_purchases DROP CONSTRAINT IF EXISTS {CHECK}")
    op.execute(
        f"ALTER TABLE credit_purchases ADD CONSTRAINT {CHECK} CHECK (amount_paise >= 0 AND "
        "((kind = 'credits' AND credits > 0) OR (kind <> 'credits' AND credits = 0 AND days > 0)))"
    )
    op.create_index(
        "ix_credit_purchases_org_kind_ends",
        "credit_purchases",
        ["organization_id", "kind", "ends_at"],
    )
    op.create_table(
        "addon_prices",
        sa.Column("code", sa.String(20), primary_key=True),
        sa.Column("rupees", sa.Integer(), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("rupees > 0 AND days > 0", name="ck_addon_prices_positive"),
    )
    op.execute("INSERT INTO addon_prices (code, rupees, days) VALUES ('inbound', 999, 30)")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON addon_prices TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS addon_prices")
    op.drop_index("ix_credit_purchases_org_kind_ends", table_name="credit_purchases")
    op.execute("DELETE FROM credit_purchases WHERE kind <> 'credits'")
    op.execute(f"ALTER TABLE credit_purchases DROP CONSTRAINT IF EXISTS {CHECK}")
    op.execute(
        f"ALTER TABLE credit_purchases ADD CONSTRAINT {CHECK} "
        "CHECK (credits > 0 AND amount_paise >= 0)"
    )
    for col in ("ends_at", "starts_at", "days", "kind"):
        op.drop_column("credit_purchases", col)
