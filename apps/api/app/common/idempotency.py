"""API-level idempotency for state-changing POSTs (`Idempotency-Key` header, api-contract.md).

The first request with a key runs and its response is stored; a retry with the same key and
the same body gets the stored response back; the same key with a different body is a 422.
Keys are scoped per organization and per operation, and expire after 24 hours.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, Index, Integer, String, func, select
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.errors import AppError
from app.database.base import Base, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

TTL = timedelta(hours=24)


class IdempotencyKey(UUIDPrimaryKeyMixin, TenantMixin, Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        Index("uq_idempotency_keys_scope_key", "organization_id", "scope", "key", unique=True),
    )

    scope: Mapped[str] = mapped_column(String(80), nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[Any] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def request_hash(body: Any) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


async def claim(
    session: AsyncSession, organization_id: uuid.UUID, scope: str, key: str, body: Any
) -> tuple[IdempotencyKey, bool]:
    """Reserve the key for this request (row-locked until the caller commits).

    Returns `(row, replay)`. `replay` is True when the key was already used with the same body:
    the caller returns `row.response_status` / `row.response_body` unchanged. Otherwise the
    caller proceeds and calls `store(row, ...)` before committing. A concurrent duplicate waits
    on the row lock, then sees the stored response."""
    if not key or len(key) > 200:
        raise AppError("invalid_idempotency_key", "Idempotency-Key must be 1-200 characters", 400)
    digest = request_hash(body)
    now = datetime.now(UTC)
    await session.execute(
        insert(IdempotencyKey)
        .values(
            id=uuid.uuid4(),
            organization_id=organization_id,
            scope=scope,
            key=key,
            request_hash=digest,
            expires_at=now + TTL,
        )
        .on_conflict_do_nothing(index_elements=["organization_id", "scope", "key"])
    )
    row = (
        await session.execute(
            select(IdempotencyKey)
            .where(
                IdempotencyKey.organization_id == organization_id,
                IdempotencyKey.scope == scope,
                IdempotencyKey.key == key,
            )
            .with_for_update()
        )
    ).scalar_one()
    if row.expires_at < now:  # stale: reuse the key for this new request
        row.request_hash, row.response_status, row.response_body = digest, None, None
        row.expires_at = now + TTL
        return row, False
    if row.request_hash != digest:
        raise AppError(
            "idempotency_key_reused",
            "This Idempotency-Key was already used with a different request",
            422,
        )
    return row, row.response_status is not None


def store(row: IdempotencyKey | None, status: int, body: Any) -> None:
    """Remember the response (call before commit; no-op for requests without a key)."""
    if row is not None:
        row.response_status, row.response_body = status, body
