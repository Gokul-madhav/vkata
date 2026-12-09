"""Usage, billing foundation, integrations (Phase 9).

- `plans` (global, read-only for the app) seeded with trial / starter / growth.
- `subscriptions`: one per organization (every existing org gets the trial plan).
- `usage_daily`: per org, day and metric, rebuilt from usage_records + calls by a worker task.
- `webhook_endpoints`: org-configured URLs; the signing secret is stored encrypted.
- `integrations`: connected apps (Google Sheets first); OAuth tokens stored encrypted.
- `outbound_deliveries`: one row per event per target (endpoint or integration), the delivery
  log with retries; `delivery_queue` (global, ids only) is how the worker finds due ones.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TENANT_TABLES = (
    "subscriptions",
    "usage_daily",
    "webhook_endpoints",
    "integrations",
    "outbound_deliveries",
)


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
    t = "plans"
    op.create_table(
        t,
        _id(),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("minutes_per_month", sa.Integer(), nullable=False),
        sa.Column("max_concurrent_calls", sa.Integer(), nullable=False),
        sa.Column("max_agents", sa.Integer(), nullable=False),
        sa.Column("max_seats", sa.Integer(), nullable=False),
        sa.Column("price_inr_month", sa.Numeric(12, 2), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _ts("created_at"),
        sa.UniqueConstraint("code", name="uq_plans_code"),
    )
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("minutes_per_month", sa.Integer),
        sa.column("max_concurrent_calls", sa.Integer),
        sa.column("max_agents", sa.Integer),
        sa.column("max_seats", sa.Integer),
        sa.column("price_inr_month", sa.Numeric),
    )
    op.bulk_insert(
        plans,
        [
            {
                "code": "trial",
                "name": "Trial",
                "minutes_per_month": 100,
                "max_concurrent_calls": 2,
                "max_agents": 2,
                "max_seats": 3,
                "price_inr_month": 0,
            },
            {
                "code": "starter",
                "name": "Starter",
                "minutes_per_month": 1000,
                "max_concurrent_calls": 5,
                "max_agents": 5,
                "max_seats": 5,
                "price_inr_month": 4999,
            },
            {
                "code": "growth",
                "name": "Growth",
                "minutes_per_month": 5000,
                "max_concurrent_calls": 20,
                "max_agents": 20,
                "max_seats": 20,
                "price_inr_month": 19999,
            },
        ],
    )

    t = "subscriptions"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "plan_id", "plans", "RESTRICT", nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_ref", sa.String(120)),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status IN ('trialing','active','past_due','cancelled')",
            name=op.f("ck_subscriptions_status"),
        ),
    )
    op.create_index("ix_subscriptions_organization_id", t, ["organization_id"])
    op.create_index("uq_subscriptions_org", t, ["organization_id"], unique=True)
    op.execute(
        "INSERT INTO subscriptions (organization_id, plan_id, status, provider, "
        "current_period_start, current_period_end) "
        "SELECT o.id, p.id, 'trialing', 'manual', date_trunc('month', now()), "
        "date_trunc('month', now()) + interval '1 month' "
        "FROM organizations o CROSS JOIN plans p WHERE p.code = 'trial'"
    )

    t = "usage_daily"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("metric", sa.String(40), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 3), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False),
        _ts("updated_at"),
    )
    op.create_index("ix_usage_daily_organization_id", t, ["organization_id"])
    op.create_index(
        "uq_usage_daily_org_date_metric",
        t,
        ["organization_id", "usage_date", "metric"],
        unique=True,
    )

    t = "webhook_endpoints"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        sa.Column("url", sa.String(2000), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("events", postgresql.ARRAY(sa.String(40)), nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        sa.Column("secret_hint", sa.String(12), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _fk(t, "created_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_index("ix_webhook_endpoints_organization_id", t, ["organization_id"])

    t = "integrations"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "config", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("credentials_encrypted", sa.Text()),
        sa.Column("account_email", sa.String(320)),
        sa.Column("events", postgresql.ARRAY(sa.String(40)), nullable=False),
        sa.Column("last_error", sa.String(500)),
        sa.Column("last_delivery_at", sa.DateTime(timezone=True)),
        _fk(t, "connected_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status IN ('connected','error','disconnected')", name=op.f("ck_integrations_status")
        ),
    )
    op.create_index("ix_integrations_organization_id", t, ["organization_id"])
    op.create_index("uq_integrations_org_kind", t, ["organization_id", "kind"], unique=True)

    t = "outbound_deliveries"
    op.create_table(
        t,
        _id(),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        _fk(t, "endpoint_id", "webhook_endpoints", "CASCADE", nullable=True),
        _fk(t, "integration_id", "integrations", "CASCADE", nullable=True),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_status_code", sa.Integer()),
        sa.Column("last_error", sa.String(500)),
        sa.Column("response_ms", sa.Integer()),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        _fk(t, "replay_of", "outbound_deliveries", "SET NULL", nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status IN ('pending','retrying','succeeded','failed')",
            name=op.f("ck_outbound_deliveries_status"),
        ),
        sa.CheckConstraint(
            "(endpoint_id IS NULL) <> (integration_id IS NULL)",
            name=op.f("ck_outbound_deliveries_one_target"),
        ),
    )
    op.create_index("ix_outbound_deliveries_organization_id", t, ["organization_id"])
    op.create_index("ix_outbound_deliveries_org_created", t, ["organization_id", "created_at"])

    t = "delivery_queue"
    op.create_table(
        t,
        sa.Column(
            "delivery_id",
            sa.Uuid(),
            sa.ForeignKey(
                "outbound_deliveries.id",
                ondelete="CASCADE",
                name="fk_delivery_queue_delivery_id_outbound_deliveries",
            ),
            primary_key=True,
        ),
        _fk(t, "organization_id", "organizations", "CASCADE", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_delivery_queue_due", t, ["due_at"])

    op.execute(f"GRANT SELECT ON plans TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON subscriptions TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON usage_daily TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON webhook_endpoints TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON integrations TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON outbound_deliveries TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON delivery_queue TO {APP_ROLE}")
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    for table in (
        "delivery_queue",
        "outbound_deliveries",
        "integrations",
        "webhook_endpoints",
        "usage_daily",
        "subscriptions",
        "plans",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
