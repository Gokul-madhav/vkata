"""Telephony (Phase 5, ADR 0002): provider webhook log, recordings, billing fields on calls.

- `call_webhook_events`: every provider callback whose call we could identify (our signed
  callback query), with the raw form payload and whether Plivo's V3 signature was valid.
  Unique (provider, dedupe_key) makes a retried callback a no-op. Tenant table, RLS forced.
- `recordings`: one row per provider recording; the file is copied into our S3 bucket.
- `calls`: provider request id, billed duration, cost, hangup details, stream id.
- `call_slots`: the reconciler extends a live call's lease (UPDATE of expires_at only).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TENANT_TABLES = ("call_webhook_events", "recordings")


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
    op.add_column("calls", sa.Column("provider_request_id", sa.String(100)))
    op.add_column("calls", sa.Column("billed_duration_s", sa.Integer()))
    op.add_column("calls", sa.Column("cost_amount", sa.Numeric(12, 5)))
    op.add_column("calls", sa.Column("cost_currency", sa.String(3)))
    op.add_column("calls", sa.Column("hangup_source", sa.String(30)))
    op.add_column("calls", sa.Column("stream_id", sa.String(100)))
    op.add_column("calls", sa.Column("last_provider_event_at", sa.DateTime(timezone=True)))

    op.create_table(
        "call_webhook_events",
        _id(),
        _fk("call_webhook_events", "organization_id", "organizations", "CASCADE", nullable=False),
        _fk("call_webhook_events", "call_id", "calls", "SET NULL", nullable=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("provider_call_id", sa.String(100)),
        sa.Column("payload", pg.JSONB(), nullable=False),
        sa.Column("signature_valid", sa.Boolean(), nullable=False),
        _ts("received_at"),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.Column("process_error", sa.String(300)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint(
            "event_type IN ('answer','ring','hangup','recording','stream')",
            name="event_type",
        ),
    )
    op.create_index(
        "ix_call_webhook_events_organization_id", "call_webhook_events", ["organization_id"]
    )
    op.create_index(
        "uq_call_webhook_events_dedupe",
        "call_webhook_events",
        ["provider", "dedupe_key"],
        unique=True,
    )
    op.create_index(
        "ix_call_webhook_events_call", "call_webhook_events", ["organization_id", "call_id"]
    )

    op.create_table(
        "recordings",
        _id(),
        _fk("recordings", "organization_id", "organizations", "CASCADE", nullable=False),
        _fk("recordings", "call_id", "calls", "CASCADE", nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_recording_id", sa.String(100), nullable=False),
        sa.Column("source_url", sa.String(1000)),
        sa.Column("s3_key", sa.String(500)),
        sa.Column("file_format", sa.String(10), nullable=False, server_default="mp3"),
        sa.Column("status", sa.String(20), nullable=False, server_default="recording"),
        sa.Column("duration_s", sa.Integer()),
        sa.Column("size_bytes", sa.BigInteger()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(300)),
        _ts("created_at"),
        _ts("updated_at"),
        sa.Column("stored_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('recording','pending','stored','failed','deleted')", name="status"
        ),
    )
    op.create_index("ix_recordings_organization_id", "recordings", ["organization_id"])
    op.create_index(
        "uq_recordings_provider_recording",
        "recordings",
        ["provider", "provider_recording_id"],
        unique=True,
    )
    op.create_index("ix_recordings_call", "recordings", ["organization_id", "call_id"])

    op.execute(f"GRANT SELECT, INSERT ON call_webhook_events TO {APP_ROLE}")
    op.execute(
        # payload: only for DPDP erasure, which strips phone numbers.
        "GRANT UPDATE (call_id, payload, processed_at, process_error, attempts) "
        f"ON call_webhook_events TO {APP_ROLE}"
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON recordings TO {APP_ROLE}")
    op.execute(f"GRANT UPDATE (expires_at) ON call_slots TO {APP_ROLE}")

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE (expires_at) ON call_slots FROM {APP_ROLE}")
    op.execute("DROP TABLE IF EXISTS recordings CASCADE")
    op.execute("DROP TABLE IF EXISTS call_webhook_events CASCADE")
    for column in (
        "last_provider_event_at",
        "stream_id",
        "hangup_source",
        "cost_currency",
        "cost_amount",
        "billed_duration_s",
        "provider_request_id",
    ):
        op.drop_column("calls", column)
