"""Test numbers: phones an org may place test calls to, managed in the app.

Until now test calls could only go to DIAL_ALLOWLIST (.env). A manager can now add a number
after confirming the person agreed to receive test calls; the test-call endpoint and the
provider guard accept either list. Campaigns never use it. Tenant table, RLS forced.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
T = "test_numbers"


def upgrade() -> None:
    op.create_table(
        T,
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey(
                "organizations.id", ondelete="CASCADE", name=f"fk_{T}_organization_id_organizations"
            ),
            nullable=False,
        ),
        sa.Column("e164", sa.String(20), nullable=False),
        sa.Column("label", sa.String(80), nullable=False, server_default=""),
        sa.Column("consent_note", sa.String(300), nullable=False, server_default=""),
        sa.Column(
            "added_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{T}_added_by_users"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_test_numbers_organization_id", T, ["organization_id"])
    op.create_index("uq_test_numbers_org_e164", T, ["organization_id", "e164"], unique=True)
    op.execute(f"GRANT SELECT, INSERT, DELETE ON {T} TO {APP_ROLE}")
    op.execute(f"ALTER TABLE {T} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {T} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {T}_tenant ON {T} FOR ALL "
        f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
    )


def downgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {T} CASCADE")
