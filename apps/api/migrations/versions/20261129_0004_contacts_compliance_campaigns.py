"""Contacts, consent, suppression, compliance profile, calling numbers, campaigns, jobs and
calls (Phase 4, ADR 0007).

- Tenant tables have RLS forced (same pattern as migrations 0002/0003).
- `dispatch_registry` and `call_slots` are global and hold ids only: the dispatcher uses them
  to find work and to count calls in flight per provider account across organizations, then
  switches to each org's tenant context. No role bypasses RLS (works on RDS too).
- `call_events` is append-only for the app; consent records can only be revoked (column grant).
- Partial unique indexes: one open call per job (queued or in flight) and one call in flight
  per number per org.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TENANT_TABLES = (
    "org_compliance_profiles",
    "phone_numbers",
    "contact_imports",
    "contacts",
    "contact_tags",
    "contact_consent_records",
    "suppression_list",
    "campaigns",
    "campaign_contacts",
    "calls",
    "call_events",
    "idempotency_keys",
)
ACTIVE = "status IN ('queued','validating','initiating','ringing','answered','in_progress')"
IN_FLIGHT = "status IN ('validating','initiating','ringing','answered','in_progress')"
CALL_STATUSES = (
    "'queued','validating','initiating','ringing','answered','in_progress',"
    "'completed','no_answer','busy','failed','cancelled','blocked_compliance'"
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


def _org(table: str) -> sa.Column[object]:
    return _fk(table, "organization_id", "organizations", "CASCADE", nullable=False)


def _check(table: str, name: str, sql: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(sql, name=f"ck_{table}_{name}")


def upgrade() -> None:  # noqa: PLR0915  (one table after another)
    op.add_column("organizations", sa.Column("max_concurrent_calls", sa.Integer()))

    op.create_table(
        "org_compliance_profiles",
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey(
                "organizations.id",
                ondelete="CASCADE",
                name="fk_org_compliance_profiles_organization_id_organizations",
            ),
            primary_key=True,
        ),
        sa.Column("kyc_status", sa.String(20), nullable=False, server_default="not_started"),
        sa.Column("kyc_document_type", sa.String(20)),
        sa.Column("kyc_reference", sa.String(100)),
        sa.Column(
            "a2p_declaration_status", sa.String(20), nullable=False, server_default="not_declared"
        ),
        sa.Column("a2p_declared_at", sa.Date()),
        sa.Column("a2p_declaration_ref", sa.String(200)),
        sa.Column("dlt_pe_id", sa.String(40)),
        sa.Column("dlt_tm_id", sa.String(40)),
        sa.Column("is_bfsi", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("bfsi_regulator", sa.String(10)),
        sa.Column("calling_window_start", sa.Time()),
        sa.Column("calling_window_end", sa.Time()),
        _fk("org_compliance_profiles", "updated_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        _check(
            "org_compliance_profiles",
            "kyc_status",
            "kyc_status IN ('not_started','submitted','approved','rejected')",
        ),
        _check(
            "org_compliance_profiles",
            "a2p_status",
            "a2p_declaration_status IN ('not_declared','confirmed')",
        ),
    )

    op.create_table(
        "phone_numbers",
        _id(),
        _org("phone_numbers"),
        sa.Column("e164", sa.String(20), nullable=False),
        sa.Column("label", sa.String(80), nullable=False, server_default=""),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("series", sa.String(10), nullable=False),
        sa.Column("dlt_header_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("a2p_declared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        _fk("phone_numbers", "created_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("e164", name="uq_phone_numbers_e164"),
        _check("phone_numbers", "series", "series IN ('140','1600','1601','landline','other')"),
        _check("phone_numbers", "status", "status IN ('active','inactive')"),
    )
    op.create_index("ix_phone_numbers_organization_id", "phone_numbers", ["organization_id"])

    op.create_table(
        "contact_imports",
        _id(),
        _org("contact_imports"),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("s3_key", sa.String(600), nullable=False),
        sa.Column("file_format", sa.String(10), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="uploaded"),
        sa.Column("columns", pg.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("column_mapping", pg.JSONB()),
        sa.Column("options", pg.JSONB()),
        sa.Column("rows_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_report_s3_key", sa.String(600)),
        sa.Column("error", sa.Text()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        _fk("contact_imports", "created_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        _check(
            "contact_imports",
            "status",
            "status IN ('uploaded','importing','completed','failed')",
        ),
    )
    op.create_index("ix_contact_imports_organization_id", "contact_imports", ["organization_id"])

    op.create_table(
        "contacts",
        _id(),
        _org("contacts"),
        sa.Column("phone_e164", sa.String(20)),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("email", sa.String(320)),
        sa.Column("language", sa.String(8), nullable=False, server_default="en-IN"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column(
            "custom_fields", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
        _fk("contacts", "import_id", "contact_imports", "SET NULL", nullable=True),
        _fk("contacts", "created_by", "users", "SET NULL", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        _ts("updated_at"),
        _check("contacts", "status", "status IN ('active','do_not_call','erased')"),
        _check("contacts", "phone_or_erased", "phone_e164 IS NOT NULL OR status = 'erased'"),
    )
    op.create_index("ix_contacts_organization_id", "contacts", ["organization_id"])
    op.create_index("ix_contacts_org_status", "contacts", ["organization_id", "status"])
    op.create_index(
        "uq_contacts_org_phone",
        "contacts",
        ["organization_id", "phone_e164"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND phone_e164 IS NOT NULL"),
    )
    op.create_index(
        "ix_contacts_custom_fields", "contacts", ["custom_fields"], postgresql_using="gin"
    )

    op.create_table(
        "contact_tags",
        _fk("contact_tags", "contact_id", "contacts", "CASCADE", nullable=False),
        sa.Column("tag", sa.String(50), nullable=False),
        _org("contact_tags"),
        sa.PrimaryKeyConstraint("contact_id", "tag", name="pk_contact_tags"),
    )
    op.create_index("ix_contact_tags_organization_id", "contact_tags", ["organization_id"])
    op.create_index("ix_contact_tags_org_tag", "contact_tags", ["organization_id", "tag"])

    op.create_table(
        "contact_consent_records",
        _id(),
        _org("contact_consent_records"),
        _fk("contact_consent_records", "contact_id", "contacts", "CASCADE", nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False, server_default="voice"),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evidence_ref", sa.String(500), nullable=False, server_default=""),
        sa.Column("dlt_registered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("dlt_consent_ref", sa.String(100)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_reason", sa.String(200)),
        _fk("contact_consent_records", "created_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        _check(
            "contact_consent_records",
            "purpose",
            "purpose IN ('promotional','service','transactional')",
        ),
        _check("contact_consent_records", "channel", "channel = 'voice'"),
        _check("contact_consent_records", "expiry", "expires_at > captured_at"),
    )
    op.create_index(
        "ix_contact_consent_records_organization_id",
        "contact_consent_records",
        ["organization_id"],
    )
    op.create_index(
        "ix_consent_contact_purpose",
        "contact_consent_records",
        ["contact_id", "purpose", "expires_at"],
    )

    op.create_table(
        "campaigns",
        _id(),
        _org("campaigns"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        _fk("campaigns", "agent_id", "agents", "RESTRICT", nullable=False),
        _fk("campaigns", "agent_version_id", "agent_versions", "RESTRICT", nullable=False),
        _fk("campaigns", "phone_number_id", "phone_numbers", "RESTRICT", nullable=True),
        sa.Column("call_category", sa.String(20), nullable=False),
        sa.Column("content_category", sa.String(30)),
        sa.Column("audience", pg.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("start_at", sa.DateTime(timezone=True)),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("window_start", sa.Time(), nullable=False),
        sa.Column("window_end", sa.Time(), nullable=False),
        sa.Column("weekdays", pg.ARRAY(sa.SmallInteger()), nullable=False),
        sa.Column("max_concurrent", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("retry_interval_min", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("retry_on", pg.ARRAY(sa.String(20)), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("launched_at", sa.DateTime(timezone=True)),
        sa.Column("stopped_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        _fk("campaigns", "created_by", "users", "SET NULL", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        _ts("updated_at"),
        _check(
            "campaigns",
            "status",
            "status IN ('draft','scheduled','running','paused','stopping','stopped','completed')",
        ),
        _check(
            "campaigns",
            "category",
            "call_category IN ('promotional','service','transactional')",
        ),
        _check("campaigns", "window", "window_start < window_end"),
        _check("campaigns", "max_concurrent", "max_concurrent BETWEEN 1 AND 100"),
        _check("campaigns", "max_attempts", "max_attempts BETWEEN 1 AND 5"),
        _check("campaigns", "retry_interval", "retry_interval_min BETWEEN 5 AND 10080"),
    )
    op.create_index("ix_campaigns_organization_id", "campaigns", ["organization_id"])

    op.create_table(
        "campaign_contacts",
        _id(),
        _org("campaign_contacts"),
        _fk("campaign_contacts", "campaign_id", "campaigns", "CASCADE", nullable=False),
        _fk("campaign_contacts", "contact_id", "contacts", "CASCADE", nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_outcome", sa.String(30)),
        sa.Column(
            "blocked_reasons",
            pg.ARRAY(sa.String(40)),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint(
            "campaign_id", "contact_id", name="uq_campaign_contacts_campaign_id_contact_id"
        ),
        _check(
            "campaign_contacts",
            "status",
            "status IN ('queued','active','done','blocked','cancelled')",
        ),
    )
    op.create_index(
        "ix_campaign_contacts_organization_id", "campaign_contacts", ["organization_id"]
    )
    op.create_index(
        "ix_campaign_contacts_due",
        "campaign_contacts",
        ["campaign_id", "status", "next_attempt_at"],
    )

    op.create_table(
        "calls",
        _id(),
        _org("calls"),
        _fk("calls", "campaign_id", "campaigns", "SET NULL", nullable=True),
        _fk("calls", "campaign_contact_id", "campaign_contacts", "SET NULL", nullable=True),
        _fk("calls", "contact_id", "contacts", "SET NULL", nullable=True),
        _fk("calls", "agent_version_id", "agent_versions", "RESTRICT", nullable=False),
        _fk("calls", "phone_number_id", "phone_numbers", "SET NULL", nullable=True),
        sa.Column("attempt_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("direction", sa.String(10), nullable=False, server_default="outbound"),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_call_id", sa.String(100)),
        sa.Column("from_e164", sa.String(20)),
        sa.Column("to_e164", sa.String(20)),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("outcome", sa.String(30)),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column(
            "blocked_reasons",
            pg.ARRAY(sa.String(40)),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        _ts("queued_at"),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("duration_s", sa.Integer()),
        sa.Column("hangup_cause", sa.String(60)),
        sa.Column("error", pg.JSONB()),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("idempotency_key", name="uq_calls_idempotency_key"),
        _check("calls", "status", f"status IN ({CALL_STATUSES})"),
    )
    op.create_index("ix_calls_organization_id", "calls", ["organization_id"])
    op.create_index(
        "uq_calls_active_per_job",
        "calls",
        ["campaign_contact_id"],
        unique=True,
        postgresql_where=sa.text(ACTIVE),
    )
    op.create_index(
        "uq_calls_in_flight_per_phone",
        "calls",
        ["organization_id", "to_e164"],
        unique=True,
        postgresql_where=sa.text(f"{IN_FLIGHT} AND to_e164 IS NOT NULL"),
    )
    op.create_index(
        "uq_calls_provider_call",
        "calls",
        ["provider", "provider_call_id"],
        unique=True,
        postgresql_where=sa.text("provider_call_id IS NOT NULL"),
    )
    op.create_index("ix_calls_org_created", "calls", ["organization_id", "created_at"])
    op.create_index(
        "ix_calls_campaign_status", "calls", ["organization_id", "campaign_id", "status"]
    )
    op.create_index("ix_calls_status_updated", "calls", ["status", "updated_at"])

    op.create_table(
        "call_events",
        _id(),
        _org("call_events"),
        _fk("call_events", "call_id", "calls", "CASCADE", nullable=False),
        sa.Column("from_status", sa.String(20)),
        sa.Column("to_status", sa.String(20), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False, server_default=""),
        sa.Column("ignored", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        _ts("created_at"),
    )
    op.create_index("ix_call_events_organization_id", "call_events", ["organization_id"])
    op.create_index("ix_call_events_call", "call_events", ["call_id", "occurred_at"])

    op.create_table(
        "suppression_list",
        _id(),
        _org("suppression_list"),
        sa.Column("phone_e164", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        _fk("suppression_list", "source_call_id", "calls", "SET NULL", nullable=True),
        sa.Column("note", sa.String(500), nullable=False, server_default=""),
        _fk("suppression_list", "created_by", "users", "SET NULL", nullable=True),
        _ts("created_at"),
        sa.UniqueConstraint(
            "organization_id", "phone_e164", name="uq_suppression_list_organization_id_phone_e164"
        ),
        _check(
            "suppression_list",
            "reason",
            "reason IN ('opt_out','complaint','manual','erasure','invalid')",
        ),
    )
    op.create_index("ix_suppression_list_organization_id", "suppression_list", ["organization_id"])

    op.create_table(
        "dispatch_registry",
        sa.Column(
            "campaign_id",
            sa.Uuid(),
            sa.ForeignKey(
                "campaigns.id",
                ondelete="CASCADE",
                name="fk_dispatch_registry_campaign_id_campaigns",
            ),
            primary_key=True,
        ),
        _org("dispatch_registry"),
        _ts("updated_at"),
    )

    op.create_table(
        "call_slots",
        sa.Column(
            "call_id",
            sa.Uuid(),
            sa.ForeignKey("calls.id", ondelete="CASCADE", name="fk_call_slots_call_id_calls"),
            primary_key=True,
        ),
        _org("call_slots"),
        _fk("call_slots", "campaign_id", "campaigns", "CASCADE", nullable=True),
        sa.Column("provider", sa.String(20), nullable=False),
        _ts("acquired_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_call_slots_provider", "call_slots", ["provider"])
    op.create_index("ix_call_slots_org", "call_slots", ["organization_id"])
    op.create_index("ix_call_slots_campaign", "call_slots", ["campaign_id"])

    op.create_table(
        "idempotency_keys",
        _id(),
        _org("idempotency_keys"),
        sa.Column("scope", sa.String(80), nullable=False),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response_status", sa.Integer()),
        sa.Column("response_body", pg.JSONB()),
        _ts("created_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_idempotency_keys_organization_id", "idempotency_keys", ["organization_id"])
    op.create_index(
        "uq_idempotency_keys_scope_key",
        "idempotency_keys",
        ["organization_id", "scope", "key"],
        unique=True,
    )

    # ---- grants: least privilege per table ----
    for table in (
        "org_compliance_profiles",
        "phone_numbers",
        "contact_imports",
        "contacts",  # soft delete / erasure only
        "campaigns",
        "campaign_contacts",
        "calls",
        "idempotency_keys",
    ):
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON contact_tags TO {APP_ROLE}")
    # Consent rows are evidence: only revocation may change them.
    op.execute(f"GRANT SELECT, INSERT ON contact_consent_records TO {APP_ROLE}")
    op.execute(
        f"GRANT UPDATE (revoked_at, revoked_reason) ON contact_consent_records TO {APP_ROLE}"
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON suppression_list TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON call_events TO {APP_ROLE}")  # append-only history
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON dispatch_registry TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON call_slots TO {APP_ROLE}")

    # ---- Row Level Security on every tenant table ----
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    for table in (
        "idempotency_keys",
        "call_slots",
        "dispatch_registry",
        "suppression_list",
        "call_events",
        "calls",
        "campaign_contacts",
        "campaigns",
        "contact_consent_records",
        "contact_tags",
        "contacts",
        "contact_imports",
        "phone_numbers",
        "org_compliance_profiles",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.drop_column("organizations", "max_concurrent_calls")
