"""Tenant context for Row Level Security, and the org-scoped repository base.

Two layers (docs/data-model.md section 6):

1. **App layer (primary):** `TenantRepository` adds `organization_id = :org` to every query and
   sets it on every insert. Business code only gets org-scoped data through it.
2. **Database layer (defence in depth):** RLS policies read `app.current_org_id`,
   `app.current_user_id` and `app.invite_token_hash`. `TenantSession` re-applies them with
   `set_config(..., is_local => true)` at the start of *every* transaction, so the context
   survives commits and is cleared when the transaction ends (pooled connections stay clean).
   Without context, the policies see NULL and every tenant row is hidden: queries fail closed.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any, ClassVar

from sqlalchemy import Connection, ForeignKey, Select, event, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, Session, SessionTransaction, mapped_column

ORG_KEY = "tenant_org_id"
USER_KEY = "tenant_user_id"
INVITE_KEY = "tenant_invite_token_hash"

_APPLY = text(
    "SELECT set_config('app.current_org_id', :org, true),"
    " set_config('app.current_user_id', :user, true),"
    " set_config('app.invite_token_hash', :invite, true)"
)


def _params(info: dict[str, Any]) -> dict[str, str]:
    return {
        "org": str(info.get(ORG_KEY) or ""),
        "user": str(info.get(USER_KEY) or ""),
        "invite": str(info.get(INVITE_KEY) or ""),
    }


class TenantSession(Session):
    """Sync session class behind every AsyncSession the api creates."""


@event.listens_for(TenantSession, "after_begin")
def _apply_context(session: Session, _tx: SessionTransaction, connection: Connection) -> None:
    connection.execute(_APPLY, _params(session.info))


async def set_tenant(
    session: AsyncSession,
    *,
    org_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    invite_token_hash: str | None = None,
) -> None:
    """Set (or replace) the context; applies to the current and all later transactions."""
    info = session.info
    if org_id is not None:
        info[ORG_KEY] = org_id
    if user_id is not None:
        info[USER_KEY] = user_id
    if invite_token_hash is not None:
        info[INVITE_KEY] = invite_token_hash
    if session.in_transaction():
        await session.execute(_APPLY, _params(info))


class TenantMixin:
    """`organization_id` on every tenant table: NOT NULL, FK, deleted with the org."""

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )


class TenantRepository[M: TenantMixin]:
    """Base for repositories over tenant tables. Every query is scoped to one organization."""

    model: ClassVar[type[Any]]

    def __init__(self, session: AsyncSession, organization_id: uuid.UUID) -> None:
        self.session = session
        self.organization_id = organization_id

    def scoped(self) -> Select[M]:
        stmt: Select[M] = select(self.model).where(
            self.model.organization_id == self.organization_id
        )
        return stmt

    async def get(self, entity_id: uuid.UUID) -> M | None:
        stmt = self.scoped().where(self.model.id == entity_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list(self, stmt: Select[M] | None = None) -> Sequence[M]:
        return (
            (await self.session.execute(stmt if stmt is not None else self.scoped()))
            .scalars()
            .all()
        )

    def add(self, entity: M) -> M:
        entity.organization_id = self.organization_id
        self.session.add(entity)
        return entity
