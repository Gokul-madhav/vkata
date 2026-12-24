"""Contacts, tags, consent records, imports and the suppression list (migration 0004)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin


class Contact(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "contacts"
    __table_args__ = (
        # One live contact per number per org (import dedupe); erased rows have no number.
        Index(
            "uq_contacts_org_phone",
            "organization_id",
            "phone_e164",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND phone_e164 IS NOT NULL"),
        ),
        Index("ix_contacts_org_status", "organization_id", "status"),
        Index("ix_contacts_custom_fields", "custom_fields", postgresql_using="gin"),
    )

    phone_e164: Mapped[str | None] = mapped_column(String(20))  # NULL only once erased
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    email: Mapped[str | None] = mapped_column(String(320))
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en-IN")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    custom_fields: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    import_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contact_imports.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ContactTag(TenantMixin, Base):
    __tablename__ = "contact_tags"
    __table_args__ = (Index("ix_contact_tags_org_tag", "organization_id", "tag"),)

    contact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True
    )
    tag: Mapped[str] = mapped_column(String(50), primary_key=True)


class ConsentRecord(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Permission to call one contact for one purpose. Only revocation ever changes a row."""

    __tablename__ = "contact_consent_records"
    __table_args__ = (Index("ix_consent_contact_purpose", "contact_id", "purpose", "expires_at"),)

    contact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)  # promotional|service|txn
    channel: Mapped[str] = mapped_column(String(10), nullable=False, default="voice")
    # web_form | ivr | paper | verbal_recorded | dlt | import | other
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    # TCCCPR 2(y): explicit consent counts once registered in the DLT Consent Register.
    dlt_registered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dlt_consent_ref: Mapped[str | None] = mapped_column(String(100))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ContactImport(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "contact_imports"

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    s3_key: Mapped[str] = mapped_column(String(600), nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)  # csv | xlsx
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # uploaded | importing | completed | failed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="uploaded")
    columns: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    column_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    options: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # tags, consent, duplicates
    rows_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_report_s3_key: Mapped[str | None] = mapped_column(String(600))
    error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    file_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class Suppression(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Never call this number again (opt-out, complaint, erasure, manual). Kept after erasure."""

    __tablename__ = "suppression_list"
    __table_args__ = (UniqueConstraint("organization_id", "phone_e164"),)

    phone_e164: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(20), nullable=False)  # opt_out|complaint|...
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # call|manual|import|api
    source_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("calls.id", ondelete="SET NULL", use_alter=True)
    )
    note: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
