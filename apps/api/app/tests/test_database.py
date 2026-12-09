"""Base model mixins and the migrated schema, against the real test database."""

from __future__ import annotations

import uuid

from sqlalchemy import MetaData, String, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.database.base import NAMING_CONVENTION, TimestampMixin, UUIDPrimaryKeyMixin


class _TestBase(DeclarativeBase):
    # Separate metadata: the probe table never reaches Alembic's target metadata.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Probe(UUIDPrimaryKeyMixin, TimestampMixin, _TestBase):
    __tablename__ = "_test_probe"
    label: Mapped[str] = mapped_column(String(20))


PROBE_TABLE = Probe.metadata.tables["_test_probe"]


async def test_mixins_give_uuid_and_timestamps(db_session: AsyncSession) -> None:
    conn = await db_session.connection()
    await conn.run_sync(PROBE_TABLE.create)  # rolled back after the test

    probe = Probe(label="first")
    db_session.add(probe)
    await db_session.flush()
    assert isinstance(probe.id, uuid.UUID)

    await db_session.refresh(probe)
    assert probe.created_at.tzinfo is not None
    assert probe.updated_at == probe.created_at
    # Postgres now() is fixed per transaction, so the bump itself can't be observed inside the
    # rolled-back test transaction; check the column is wired to update on every UPDATE.
    assert PROBE_TABLE.c.updated_at.onupdate is not None


async def test_db_generates_uuid_when_python_does_not(db_session: AsyncSession) -> None:
    conn = await db_session.connection()
    await conn.run_sync(PROBE_TABLE.create)
    new_id = await db_session.scalar(
        text("INSERT INTO _test_probe (label) VALUES ('raw') RETURNING id")
    )
    assert isinstance(new_id, uuid.UUID)


async def test_rows_do_not_leak_between_tests(db_session: AsyncSession) -> None:
    exists = await db_session.scalar(text("SELECT to_regclass('_test_probe') IS NOT NULL"))
    assert exists is False


async def test_migrations_installed_extensions(db_session: AsyncSession) -> None:
    rows = await db_session.scalars(select(text("extname")).select_from(text("pg_extension")))
    assert {"vector", "pgcrypto"} <= set(rows)
    version = await db_session.scalar(text("SELECT version_num FROM alembic_version"))
    assert version == "0010"
