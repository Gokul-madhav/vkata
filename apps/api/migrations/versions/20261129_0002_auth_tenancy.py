"""Auth and multi-tenancy: users, organizations, members, invitations, refresh tokens, audit logs,
the `app_user` role and Row Level Security policies (docs/data-model.md section 6).

The api connects as `app_user` (LOGIN, no BYPASSRLS, not the table owner); migrations run as the
owner. Its password comes from APP_DB_PASSWORD (default `vkata_app` only for local/test/ci).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ROLES = "('viewer', 'agent', 'manager', 'admin', 'owner')"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
USER = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
INVITE = "NULLIF(current_setting('app.invite_token_hash', true), '')"


def _app_password() -> str:
    pw = os.environ.get("APP_DB_PASSWORD", "")
    if not pw:
        if os.environ.get("ENVIRONMENT", "local") not in ("local", "test", "ci"):
            raise RuntimeError("APP_DB_PASSWORD must be set outside local/test/ci")
        pw = "vkata_app"
    return pw


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def _id() -> sa.Column[object]:
    return sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    op.create_table(
        "users",
        _id(),
        sa.Column("email", pg.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "password_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "organizations",
        _id(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("settings", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("recording_retention_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("transcript_retention_days", sa.Integer(), nullable=False, server_default="180"),
        *_timestamps(),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_table(
        "organization_members",
        _id(),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey(
                "organizations.id",
                ondelete="CASCADE",
                name="fk_organization_members_organization_id_organizations",
            ),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id", ondelete="CASCADE", name="fk_organization_members_user_id_users"
            ),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint(
            "organization_id", "user_id", name="uq_organization_members_organization_id_user_id"
        ),
        sa.CheckConstraint(f"role IN {ROLES}", name="ck_organization_members_role"),
    )
    op.create_index(
        "ix_organization_members_organization_id", "organization_members", ["organization_id"]
    )
    op.create_index("ix_organization_members_user_id", "organization_members", ["user_id"])

    op.create_table(
        "invitations",
        _id(),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey(
                "organizations.id",
                ondelete="CASCADE",
                name="fk_invitations_organization_id_organizations",
            ),
            nullable=False,
        ),
        sa.Column("email", pg.CITEXT(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "invited_by_user_id",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_invitations_invited_by_user_id_users"
            ),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column(
            "accepted_by_user_id",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_invitations_accepted_by_user_id_users"
            ),
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        sa.CheckConstraint(f"role IN {ROLES}", name="ck_invitations_role"),
    )
    op.create_index("ix_invitations_organization_id", "invitations", ["organization_id"])
    op.create_index(
        "uq_invitations_pending_email",
        "invitations",
        ["organization_id", "email"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )

    op.create_table(
        "refresh_tokens",
        _id(),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_refresh_tokens_user_id_users"),
            nullable=False,
        ),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])

    op.create_table(
        "audit_logs",
        _id(),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey(
                "organizations.id",
                ondelete="CASCADE",
                name="fk_audit_logs_organization_id_organizations",
            ),
        ),
        sa.Column(
            "actor_user_id",
            sa.Uuid(),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_audit_logs_actor_user_id_users"
            ),
        ),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.Uuid()),
        sa.Column("before", pg.JSONB()),
        sa.Column("after", pg.JSONB()),
        sa.Column("ip", pg.INET()),
        sa.Column("request_id", sa.String(128)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_audit_logs_org_created", "audit_logs", ["organization_id", "created_at"])

    # ---- app role (created once per cluster; grants are per database) ----
    op.execute(
        sa.text("SELECT set_config('vkata.app_pw', :pw, true)").bindparams(pw=_app_password())
    )
    # APP_ROLE is a constant; the password goes through format('%L').
    op.execute(
        f"""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            EXECUTE format('CREATE ROLE {APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB'
                           ' NOCREATEROLE PASSWORD %L', current_setting('vkata.app_pw'));
          ELSE
            EXECUTE format('ALTER ROLE {APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD %L',
                           current_setting('vkata.app_pw'));
          END IF;
        END $$;
        """
    )
    op.execute(f"GRANT CONNECT ON DATABASE {_current_db()} TO {APP_ROLE}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    for table in (
        "users",
        "organizations",
        "organization_members",
        "invitations",
        "refresh_tokens",
    ):
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")
    # Audit log is append-only for the app.
    op.execute(f"GRANT SELECT, INSERT ON audit_logs TO {APP_ROLE}")

    # ---- Row Level Security ----
    for table in ("organization_members", "invitations", "audit_logs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    # Members: org members see their org; a user also sees their own memberships (org switcher).
    # Writes only inside the org context.
    op.execute(
        f"CREATE POLICY members_select ON organization_members FOR SELECT USING (organization_id = {ORG} OR user_id = {USER})"
    )
    op.execute(
        f"CREATE POLICY members_insert ON organization_members FOR INSERT WITH CHECK (organization_id = {ORG})"
    )
    op.execute(
        f"CREATE POLICY members_update ON organization_members FOR UPDATE USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
    )
    op.execute(
        f"CREATE POLICY members_delete ON organization_members FOR DELETE USING (organization_id = {ORG})"
    )

    # Invitations: the org sees its own; a token holder can read exactly that one invitation.
    op.execute(
        f"CREATE POLICY invitations_select ON invitations FOR SELECT USING (organization_id = {ORG} OR token_hash = {INVITE})"
    )
    op.execute(
        f"CREATE POLICY invitations_insert ON invitations FOR INSERT WITH CHECK (organization_id = {ORG})"
    )
    op.execute(
        f"CREATE POLICY invitations_update ON invitations FOR UPDATE USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
    )
    op.execute(
        f"CREATE POLICY invitations_delete ON invitations FOR DELETE USING (organization_id = {ORG})"
    )

    # Audit: read own org; insert own org or account-level (NULL org) events. No update/delete.
    op.execute(
        f"CREATE POLICY audit_select ON audit_logs FOR SELECT USING (organization_id = {ORG})"
    )
    op.execute(
        f"CREATE POLICY audit_insert ON audit_logs FOR INSERT WITH CHECK (organization_id IS NULL OR organization_id = {ORG})"
    )


def _current_db() -> str:
    name = op.get_bind().execute(sa.text("SELECT current_database()")).scalar_one()
    return '"' + str(name).replace('"', '""') + '"'


def downgrade() -> None:
    for table in (
        "audit_logs",
        "refresh_tokens",
        "invitations",
        "organization_members",
        "organizations",
        "users",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    # The role is shared by every database in the cluster; it is left in place on purpose.
