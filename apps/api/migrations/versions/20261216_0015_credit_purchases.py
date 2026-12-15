"""Buying credits with Razorpay: credit_purchases (tenant) and payment_routes (global, ids only).

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "credit_purchases",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("pack", sa.String(20), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("provider_order_id", sa.String(40), nullable=False, unique=True),
        sa.Column("provider_payment_id", sa.String(40)),
        sa.Column("status", sa.String(10), nullable=False, server_default="created"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('created','paid','failed')", name="ck_credit_purchases_status"
        ),
        sa.CheckConstraint("credits > 0 AND amount_paise > 0", name="ck_credit_purchases_positive"),
    )
    op.create_index("ix_credit_purchases_organization_id", "credit_purchases", ["organization_id"])
    op.create_index(
        "ix_credit_purchases_org_paid", "credit_purchases", ["organization_id", "paid_at"]
    )
    op.create_table(
        "payment_routes",
        sa.Column("provider_order_id", sa.String(40), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column(
            "purchase_id",
            sa.Uuid(),
            sa.ForeignKey("credit_purchases.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON credit_purchases TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON payment_routes TO {APP_ROLE}")
    op.execute("ALTER TABLE credit_purchases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE credit_purchases FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY credit_purchases_tenant ON credit_purchases FOR ALL "
        f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS payment_routes")
    op.execute("DROP TABLE IF EXISTS credit_purchases CASCADE")
