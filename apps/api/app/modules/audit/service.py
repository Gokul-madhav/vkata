"""Audit log writer. Callers pass only the fields that changed; anything that looks like a
secret is dropped, and emails are masked, so audit rows never hold credentials or PII dumps."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.email import mask_email
from app.modules.audit.models import AuditLog
from shared_schemas.logging import get_request_id

_SECRET_HINTS = ("password", "token", "secret", "hash", "key")


def _scrub(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    clean: dict[str, Any] = {}
    for k, value in data.items():
        if any(h in k.lower() for h in _SECRET_HINTS):
            continue
        v = mask_email(value) if k == "email" and isinstance(value, str) else value
        clean[k] = str(v) if isinstance(v, uuid.UUID) else v
    return clean


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request is not None and request.client else None


def record(
    session: AsyncSession,
    *,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Adds the row to the session; it is written in the caller's transaction."""
    row = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before=_scrub(before),
        after=_scrub(after),
        ip=client_ip(request),
        request_id=get_request_id(),
    )
    session.add(row)
    return row
