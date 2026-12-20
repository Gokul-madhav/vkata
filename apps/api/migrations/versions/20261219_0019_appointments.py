"""Calendar: `appointments` (bookings made by the voice agent or by hand, and blocked time).

Revision ID: 0019
Revises: 0018
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"


def _fk(name: str, target: str) -> sa.Column[Any]:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(f"{target}.id", ondelete="SET NULL"))


def _ts(name: str, *, default: bool = False) -> sa.Column[Any]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now() if default else None,
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        _ts("starts_at"),
        _ts("ends_at"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone_e164", sa.String(20)),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        _fk("call_id", "calls"),
        _fk("contact_id", "contacts"),
        _fk("created_by", "users"),
        _ts("created_at", default=True),
        _ts("updated_at", default=True),
        sa.CheckConstraint("kind IN ('appointment','blocked')", name="kind"),
        sa.CheckConstraint("status IN ('booked','completed','no_show','cancelled')", name="status"),
        sa.CheckConstraint("source IN ('voice_agent','manual')", name="source"),
        sa.CheckConstraint("ends_at > starts_at", name="times"),
    )
    op.create_index("ix_appointments_organization_id", "appointments", ["organization_id"])
    op.create_index("ix_appointments_org_starts", "appointments", ["organization_id", "starts_at"])
    op.create_index("ix_appointments_call", "appointments", ["organization_id", "call_id"])
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON appointments TO {APP_ROLE}")
    op.execute("ALTER TABLE appointments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE appointments FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY appointments_tenant ON appointments FOR ALL "
        f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS appointments CASCADE")
