from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Admin, SessionDep
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.modules.audit.models import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None
    request_id: str | None
    created_at: datetime


@router.get("", response_model=Page[AuditLogOut])
async def list_audit_logs(
    ctx: Admin,
    session: SessionDep,
    paging: Annotated[PageParams, Depends(page_params)],
    action: Annotated[str | None, Query(max_length=64)] = None,
) -> Page[AuditLogOut]:
    stmt = select(AuditLog).where(AuditLog.organization_id == ctx.organization_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    stmt = apply_keyset(stmt, paging, AuditLog.created_at, AuditLog.id, descending=True)
    rows = list((await session.execute(stmt)).scalars().all())
    page, cursor = split_page(rows, paging, lambda r: (r.created_at, r.id))
    items = [
        AuditLogOut(
            id=r.id,
            actor_user_id=r.actor_user_id,
            action=r.action,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            before=r.before,
            after=r.after,
            ip=str(r.ip) if r.ip is not None else None,
            request_id=r.request_id,
            created_at=r.created_at,
        )
        for r in page
    ]
    return Page(items=items, next_cursor=cursor)
