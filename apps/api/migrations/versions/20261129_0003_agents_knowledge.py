"""Agents, immutable agent versions, knowledge documents and pgvector chunks (Phase 3).

- `agent_versions` can never change: a BEFORE UPDATE trigger raises, and the app role has no
  UPDATE or DELETE grant on it.
- `knowledge_chunks.embedding` is vector(1536) (OpenAI text-embedding-3-small) with an HNSW
  cosine index; queries always filter by organization and agent first.
- Every table is tenant-scoped with RLS forced (same pattern as migration 0002).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql as pg

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "app_user"
ORG = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
TABLES = ("agents", "agent_versions", "knowledge_documents", "knowledge_chunks")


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
    op.create_table(
        "agents",
        _id(),
        _fk("agents", "organization_id", "organizations", "CASCADE", nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("draft_config", pg.JSONB(), nullable=False),
        sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("current_version_id", sa.Uuid()),  # FK added after agent_versions exists
        sa.Column("published_revision", sa.Integer()),
        _fk("agents", "created_by", "users", "SET NULL", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_index("ix_agents_organization_id", "agents", ["organization_id"])

    op.create_table(
        "agent_versions",
        _id(),
        _fk("agent_versions", "organization_id", "organizations", "CASCADE", nullable=False),
        _fk("agent_versions", "agent_id", "agents", "CASCADE", nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("config", pg.JSONB(), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("prompt_template_version", sa.String(40), nullable=False),
        sa.Column("languages", pg.ARRAY(sa.String(8)), nullable=False),
        sa.Column("stt_provider", sa.String(40), nullable=False),
        sa.Column("stt_model", sa.String(80), nullable=False),
        sa.Column("llm_provider", sa.String(40), nullable=False),
        sa.Column("llm_model", sa.String(80), nullable=False),
        sa.Column("tts_provider", sa.String(40), nullable=False),
        sa.Column("tts_model", sa.String(80), nullable=False),
        sa.Column("note", sa.String(500)),
        _fk("agent_versions", "published_by", "users", "SET NULL", nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("agent_id", "version_no", name="uq_agent_versions_agent_id_version_no"),
    )
    op.create_index("ix_agent_versions_organization_id", "agent_versions", ["organization_id"])
    op.create_index("ix_agent_versions_agent_id", "agent_versions", ["agent_id"])
    op.create_foreign_key(
        "fk_agents_current_version_id_agent_versions",
        "agents",
        "agent_versions",
        ["current_version_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(
        """
        CREATE FUNCTION agent_versions_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'agent_versions rows are immutable (version %)', OLD.id
            USING ERRCODE = 'restrict_violation';
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER agent_versions_no_update BEFORE UPDATE ON agent_versions "
        "FOR EACH ROW EXECUTE FUNCTION agent_versions_immutable()"
    )

    op.create_table(
        "knowledge_documents",
        _id(),
        _fk("knowledge_documents", "organization_id", "organizations", "CASCADE", nullable=False),
        _fk("knowledge_documents", "agent_id", "agents", "CASCADE", nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("filename", sa.String(255)),
        sa.Column("s3_key", sa.String(1024)),
        sa.Column("mime", sa.String(100)),
        sa.Column("size_bytes", sa.BigInteger()),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("faq_question", sa.Text()),
        sa.Column("faq_answer", sa.Text()),
        sa.Column("status", sa.String(12), nullable=False, server_default="uploaded"),
        sa.Column("error", sa.String(500)),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedding_model", sa.String(80)),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        _fk("knowledge_documents", "created_by", "users", "SET NULL", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("kind IN ('file', 'faq')", name="ck_knowledge_documents_kind"),
        sa.CheckConstraint(
            "status IN ('uploaded', 'processing', 'ready', 'failed')",
            name="ck_knowledge_documents_status",
        ),
    )
    op.create_index(
        "ix_knowledge_documents_organization_id", "knowledge_documents", ["organization_id"]
    )
    op.create_index("ix_knowledge_documents_agent_id", "knowledge_documents", ["agent_id"])
    op.create_index(
        "uq_knowledge_documents_agent_sha256",
        "knowledge_documents",
        ["agent_id", "sha256"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "knowledge_chunks",
        _id(),
        _fk("knowledge_chunks", "organization_id", "organizations", "CASCADE", nullable=False),
        _fk("knowledge_chunks", "agent_id", "agents", "CASCADE", nullable=False),
        _fk("knowledge_chunks", "document_id", "knowledge_documents", "CASCADE", nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column("embedding_model", sa.String(80), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        _ts("created_at"),
    )
    op.create_index("ix_knowledge_chunks_organization_id", "knowledge_chunks", ["organization_id"])
    op.create_index("ix_knowledge_chunks_document_id", "knowledge_chunks", ["document_id"])
    op.create_index(
        "ix_knowledge_chunks_org_agent", "knowledge_chunks", ["organization_id", "agent_id"]
    )
    op.create_index(
        "ix_knowledge_chunks_embedding_hnsw",
        "knowledge_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    # ---- grants: least privilege per table ----
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON agents TO {APP_ROLE}")  # soft delete only
    op.execute(f"GRANT SELECT, INSERT ON agent_versions TO {APP_ROLE}")  # immutable
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON knowledge_documents TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON knowledge_chunks TO {APP_ROLE}")  # re-chunking

    # ---- Row Level Security ----
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
            f"USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG})"
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS knowledge_chunks CASCADE")
    op.execute("DROP TABLE IF EXISTS knowledge_documents CASCADE")
    op.execute(
        "ALTER TABLE agents DROP CONSTRAINT IF EXISTS fk_agents_current_version_id_agent_versions"
    )
    op.execute("DROP TABLE IF EXISTS agent_versions CASCADE")
    op.execute("DROP FUNCTION IF EXISTS agent_versions_immutable()")
    op.execute("DROP TABLE IF EXISTS agents CASCADE")
