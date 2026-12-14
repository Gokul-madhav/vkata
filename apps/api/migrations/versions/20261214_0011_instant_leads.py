"""Instant leads: a lead page or form per agent, and a call a few minutes after each lead.

- `campaigns.kind`: `list` (a campaign over a contact list, as before) or `instant` (one
  always-on campaign per agent that new leads join; it never "completes").
- `instant_setups` (tenant): one per agent. Calling rules, the source mode (our web page or the
  owner's own site), the page content (JSON, rendered by the api) and the intake key.
- `instant_leads` (tenant): every lead that arrived, what happened to it and its call.
- `instant_routes` (global, ids only): public page slug / intake key -> organization and agent.
  Public requests have no login, so this is how they find the tenant; the rest of the request
  runs in that tenant's RLS context (same pattern as `dispatch_registry`).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TENANT_TABLES = ("instant_setups", "instant_leads")


def _id() -> sa.Column[object]:
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _ts(name: str) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _fk(table: str, column: str, ref: str, ondelete: str, *, nullable: bool) -> sa.Column[object]:
    return sa.Column(
        column,
        sa.Uuid(),
        sa.ForeignKey(f"{ref}.id", ondelete=ondelete, name=f"fk_{table}_{column}_{ref}"),
        nullable=nullable,
    )


def upgrade() -> None:
    op.add_column(
        "campaigns",
        sa.Column("kind", sa.String(10), nullable=False, server_default="list"),
    )
    op.create_check_constraint("ck_campaigns_kind", "campaigns", "kind IN ('list','instant')")

    t = "instant_setups"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "agent_id", "agents", "CASCADE", nullable=False),
        _fk(t, "campaign_id", "campaigns", "SET NULL", nullable=True),
        _fk(t, "phone_number_id", "phone_numbers", "SET NULL", nullable=True),
        sa.Column("live", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source_mode", sa.String(10), nullable=False, server_default="undecided"),
        sa.Column("call_category", sa.String(20), nullable=False, server_default="service"),
        sa.Column("delay_s", sa.Integer(), nullable=False, server_default="300"),
        sa.Column("after_hours", sa.String(12), nullable=False, server_default="call_later"),
        sa.Column("window_start", sa.Time(), nullable=False, server_default="10:00"),
        sa.Column("window_end", sa.Time(), nullable=False, server_default="19:00"),
        sa.Column(
            "weekdays",
            postgresql.ARRAY(sa.SmallInteger()),
            nullable=False,
            server_default="{0,1,2,3,4,5}",
        ),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("retry_interval_min", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("slug", sa.String(40), nullable=False),
        sa.Column("intake_key", sa.String(48), nullable=False),
        sa.Column("page", postgresql.JSONB(), nullable=True),
        sa.Column("page_built_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("business_name", sa.String(80), nullable=False, server_default=""),
        sa.Column("consent_text", sa.String(400), nullable=False, server_default=""),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("agent_id", name="uq_instant_setups_agent_id"),
        sa.UniqueConstraint("slug", name="uq_instant_setups_slug"),
        sa.UniqueConstraint("intake_key", name="uq_instant_setups_intake_key"),
        sa.CheckConstraint(
            "source_mode IN ('undecided','page','own_site')", name="ck_instant_setups_source_mode"
        ),
        sa.CheckConstraint(
            "after_hours IN ('call_later','hold','skip')", name="ck_instant_setups_after_hours"
        ),
        sa.CheckConstraint("delay_s BETWEEN 0 AND 86400", name="ck_instant_setups_delay"),
        sa.CheckConstraint("window_start < window_end", name="ck_instant_setups_window"),
    )
    op.create_index("ix_instant_setups_organization_id", t, ["organization_id"])

    t = "instant_leads"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "agent_id", "agents", "CASCADE", nullable=False),
        _fk(t, "contact_id", "contacts", "SET NULL", nullable=True),
        _fk(t, "call_id", "calls", "SET NULL", nullable=True),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("phone_e164", sa.String(20), nullable=True),
        sa.Column("fields", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("consent_text", sa.String(400), nullable=False, server_default=""),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False, server_default=""),
        sa.Column("call_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_hash", sa.String(64), nullable=False, server_default=""),
        _ts("created_at"),
        sa.CheckConstraint("source IN ('page','webhook','test')", name="ck_instant_leads_source"),
        sa.CheckConstraint(
            "status IN ('scheduled','held','skipped','waiting','duplicate')",
            name="ck_instant_leads_status",
        ),
    )
    op.create_index("ix_instant_leads_organization_id", t, ["organization_id"])
    op.create_index("ix_instant_leads_org_created", t, ["organization_id", "created_at"])
    op.create_index("ix_instant_leads_agent_created", t, ["agent_id", "created_at"])

    t = "instant_routes"
    op.create_table(
        t,
        sa.Column("key", sa.String(48), primary_key=True),
        sa.Column("kind", sa.String(6), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        _fk(t, "setup_id", "instant_setups", "CASCADE", nullable=False),
        sa.CheckConstraint("kind IN ('page','intake')", name="ck_instant_routes_kind"),
    )
    op.create_index("ix_instant_routes_setup_id", t, ["setup_id"])

    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON instant_setups TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON instant_leads TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON instant_routes TO {APP_ROLE}")
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    for table in ("instant_routes", "instant_leads", "instant_setups"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.drop_constraint("ck_campaigns_kind", "campaigns", type_="check")
    op.drop_column("campaigns", "kind")
