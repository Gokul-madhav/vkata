from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select

from app.common.pagination import PageParams, apply_keyset, split_page
from app.database.tenant import TenantRepository
from app.modules.auth.models import User
from app.modules.members.models import Invitation, OrganizationMember
from app.modules.members.roles import Role
from app.modules.members.schemas import InvitationStatus


class MemberRepository(TenantRepository[OrganizationMember]):
    model = OrganizationMember

    async def by_user(self, user_id: object) -> OrganizationMember | None:
        stmt = self.scoped().where(OrganizationMember.user_id == user_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def owner_count(self) -> int:
        stmt = (
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.organization_id == self.organization_id,
                OrganizationMember.role == Role.OWNER.value,
            )
        )
        return int(await self.session.scalar(stmt) or 0)


class InvitationRepository(TenantRepository[Invitation]):
    model = Invitation

    async def pending_for(self, email: str) -> Sequence[Invitation]:
        stmt = self.scoped().where(
            Invitation.email == email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        return await self.list(stmt)


def invitation_status(inv: Invitation, now: datetime) -> InvitationStatus:
    if inv.revoked_at is not None:
        return "revoked"
    if inv.accepted_at is not None:
        return "accepted"
    return "expired" if inv.expires_at <= now else "pending"


async def list_members_with_users(
    repo: MemberRepository, params: PageParams
) -> tuple[list[tuple[OrganizationMember, User]], str | None]:
    stmt = (
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == repo.organization_id)
    )
    stmt = apply_keyset(stmt, params, OrganizationMember.created_at, OrganizationMember.id)
    rows: list[tuple[OrganizationMember, User]] = [
        (m, u) for m, u in (await repo.session.execute(stmt)).all()
    ]
    return split_page(rows, params, lambda r: (r[0].created_at, r[0].id))
