"""Members and invitations of the current organization, plus invitation preview/accept."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    Admin,
    CurrentUser,
    EmailDep,
    OrgContext,
    RedisDep,
    SessionDep,
    SettingsDep,
    Viewer,
)
from app.common import rate_limit
from app.common.email import EmailMessage
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.common.rate_limit import Limit
from app.core.errors import AppError
from app.core.security import new_token, token_hash
from app.database.tenant import set_tenant
from app.modules.audit import service as audit
from app.modules.audit.actions import (
    INVITATION_ACCEPTED,
    INVITATION_CREATED,
    INVITATION_REVOKED,
    MEMBER_REMOVED,
    MEMBER_ROLE_CHANGED,
)
from app.modules.auth.models import User
from app.modules.auth.service import now
from app.modules.billing import service as billing
from app.modules.conversations.models import FollowUpTask
from app.modules.members.models import Invitation, OrganizationMember
from app.modules.members.repository import (
    InvitationRepository,
    MemberRepository,
    invitation_status,
    list_members_with_users,
)
from app.modules.members.roles import Role, can_assign, can_manage
from app.modules.members.schemas import (
    InvitationCreate,
    InvitationOut,
    InvitationPreview,
    InvitationToken,
    MemberOut,
    MemberRoleUpdate,
)
from app.modules.organizations.models import Organization

router = APIRouter(tags=["members"])
Paging = Annotated[PageParams, Depends(page_params)]


def _member_out(m: OrganizationMember, u: User) -> MemberOut:
    return MemberOut(
        id=m.id,
        organization_id=m.organization_id,
        user_id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=Role(m.role),
        joined_at=m.created_at,
    )


def _invitation_out(inv: Invitation) -> InvitationOut:
    return InvitationOut(
        id=inv.id,
        email=inv.email,
        role=Role(inv.role),
        status=invitation_status(inv, now()),
        expires_at=inv.expires_at,
        created_at=inv.created_at,
        invited_by_user_id=inv.invited_by_user_id,
    )


def _member_not_found() -> AppError:
    return AppError("member_not_found", "Member not found", 404)


async def _target(
    ctx: OrgContext, repo: MemberRepository, member_id: uuid.UUID
) -> OrganizationMember:
    target = await repo.get(member_id)  # scoped to ctx's org: other orgs' members are 404
    if target is None:
        raise _member_not_found()
    return target


async def _guard_last_owner(repo: MemberRepository, target: OrganizationMember) -> None:
    if target.role == Role.OWNER.value and await repo.owner_count() <= 1:
        raise AppError("last_owner", "An organization must keep at least one owner", 409)


# ---- members ----


@router.get("/orgs/current/members", response_model=Page[MemberOut])
async def list_members(ctx: Viewer, session: SessionDep, paging: Paging) -> Page[MemberOut]:
    rows, cursor = await list_members_with_users(
        MemberRepository(session, ctx.organization_id), paging
    )
    return Page(items=[_member_out(m, u) for m, u in rows], next_cursor=cursor)


@router.patch("/orgs/current/members/{member_id}", response_model=MemberOut)
async def change_role(
    member_id: uuid.UUID, body: MemberRoleUpdate, ctx: Admin, session: SessionDep, request: Request
) -> MemberOut:
    repo = MemberRepository(session, ctx.organization_id)
    target = await _target(ctx, repo, member_id)
    if target.user_id == ctx.user.id:
        raise AppError("cannot_change_own_role", "You can't change your own role", 403)
    if not can_manage(ctx.role, Role(target.role)) or not can_assign(ctx.role, body.role):
        raise AppError("insufficient_role", "Only an owner can grant or change the owner role", 403)
    if body.role is not Role.OWNER:
        await _guard_last_owner(repo, target)
    before = target.role
    if before != body.role.value:
        target.role = body.role.value
        audit.record(
            session, action=MEMBER_ROLE_CHANGED, entity_type="member", entity_id=target.id,
            organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
            before={"role": before}, after={"role": body.role.value}, request=request,
        )  # fmt: skip
        await session.commit()
    user = await session.get(User, target.user_id)
    if user is None:  # FK cascade makes this unreachable; kept for the type checker
        raise _member_not_found()
    return _member_out(target, user)


@router.delete("/orgs/current/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    member_id: uuid.UUID, ctx: Admin, session: SessionDep, request: Request
) -> Response:
    repo = MemberRepository(session, ctx.organization_id)
    target = await _target(ctx, repo, member_id)
    if target.user_id != ctx.user.id and not can_manage(ctx.role, Role(target.role)):
        raise AppError("insufficient_role", "Only an owner can remove an owner", 403)
    await _guard_last_owner(repo, target)
    audit.record(
        session, action=MEMBER_REMOVED, entity_type="member", entity_id=target.id,
        organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        before={"role": target.role, "user_id": target.user_id}, request=request,
    )  # fmt: skip
    # Their open follow-ups go back to Unassigned, or nobody would see them.
    await session.execute(
        update(FollowUpTask)
        .where(
            FollowUpTask.organization_id == ctx.organization_id,
            FollowUpTask.assigned_to == target.user_id,
            FollowUpTask.status == "open",
        )
        .values(assigned_to=None, updated_at=now())
    )
    await session.delete(target)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- invitations (admin) ----


@router.post(
    "/orgs/current/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED
)
async def create_invitation(
    body: InvitationCreate,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    email_sender: EmailDep,
    redis: RedisDep,
    request: Request,
) -> InvitationOut:
    if ctx.user.email_verified_at is None:
        raise AppError(
            "email_not_verified", "Verify your email address before inviting people", 403
        )
    if not can_assign(ctx.role, body.role):
        raise AppError("insufficient_role", "Only an owner can invite an owner", 403)
    members = MemberRepository(session, ctx.organization_id)
    existing_user = await session.scalar(select(User.id).where(User.email == body.email))
    if existing_user is not None and await members.by_user(existing_user) is not None:
        raise AppError("already_member", "This person is already a member", 409)
    # Each invitation is an email to an address the admin types: not a way to send spam.
    await rate_limit.hit(
        redis, Limit.parse("invite_org", settings.rate_invite_org), str(ctx.organization_id)
    )

    invitations = InvitationRepository(session, ctx.organization_id)
    for old in await invitations.pending_for(body.email):  # re-invite replaces the old link
        old.revoked_at = now()
    await session.flush()
    await billing.require_seat_room(session, ctx.organization_id)  # Phase 9 plan limit
    token, digest = new_token()
    inv = invitations.add(
        Invitation(
            email=body.email,
            role=body.role.value,
            token_hash=digest,
            invited_by_user_id=ctx.user.id,
            expires_at=now() + timedelta(days=settings.invitation_ttl_days),
        )
    )
    await session.flush()
    audit.record(
        session, action=INVITATION_CREATED, entity_type="invitation", entity_id=inv.id,
        organization_id=ctx.organization_id, actor_user_id=ctx.user.id,
        after={"email": body.email, "role": body.role.value}, request=request,
    )  # fmt: skip
    org = await session.get(Organization, ctx.organization_id)
    await session.commit()
    org_name = org.name if org else "an organization"
    link = f"{settings.web_base_url}/invite#token={token}"
    await email_sender.send(
        EmailMessage(
            to=body.email,
            subject=f"You're invited to join {org_name} on Vakta",
            text=(
                f"{ctx.user.full_name} invited you to join {org_name} as {body.role.value}.\n\n"
                f"Accept the invitation:\n{link}\n\n"
                f"The link works for {settings.invitation_ttl_days} days."
            ),
        )
    )
    return _invitation_out(inv)


@router.get("/orgs/current/invitations", response_model=Page[InvitationOut])
async def list_invitations(ctx: Admin, session: SessionDep, paging: Paging) -> Page[InvitationOut]:
    repo = InvitationRepository(session, ctx.organization_id)
    stmt = repo.scoped().where(Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None))
    stmt = apply_keyset(stmt, paging, Invitation.created_at, Invitation.id, descending=True)
    rows, cursor = split_page(list(await repo.list(stmt)), paging, lambda i: (i.created_at, i.id))
    return Page(items=[_invitation_out(i) for i in rows], next_cursor=cursor)


@router.delete("/orgs/current/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: uuid.UUID, ctx: Admin, session: SessionDep, request: Request
) -> Response:
    inv = await InvitationRepository(session, ctx.organization_id).get(invitation_id)
    if inv is None:
        raise AppError("invitation_not_found", "Invitation not found", 404)
    if inv.accepted_at is None and inv.revoked_at is None:
        inv.revoked_at = now()
        audit.record(
            session, action=INVITATION_REVOKED, entity_type="invitation", entity_id=inv.id,
            organization_id=ctx.organization_id, actor_user_id=ctx.user.id, request=request,
        )  # fmt: skip
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- invitation holder ----


async def _by_token(session: SessionDep, token: str) -> Invitation:
    digest = token_hash(token)
    # RLS lets a session read exactly the invitation whose token it holds.
    await set_tenant(session, invite_token_hash=digest)
    inv = (
        await session.execute(select(Invitation).where(Invitation.token_hash == digest))
    ).scalar_one_or_none()
    if inv is None:
        raise AppError("invitation_not_found", "This invitation link is invalid", 404)
    return inv


@router.post("/invitations/preview", response_model=InvitationPreview)
async def preview_invitation(body: InvitationToken, session: SessionDep) -> InvitationPreview:
    inv = await _by_token(session, body.token)
    org = await session.get(Organization, inv.organization_id)
    return InvitationPreview(
        organization_name=org.name if org else "",
        email=inv.email,
        role=Role(inv.role),
        status=invitation_status(inv, now()),
        expires_at=inv.expires_at,
    )


@router.post("/invitations/accept", response_model=MemberOut)
async def accept_invitation(
    body: InvitationToken, user: CurrentUser, session: SessionDep, request: Request
) -> MemberOut:
    inv = await _by_token(session, body.token)
    state = invitation_status(inv, now())
    if state != "pending":
        raise AppError(f"invitation_{state}", f"This invitation is {state}", 409)
    if inv.email.lower() != user.email.lower():
        raise AppError(
            "invitation_email_mismatch",
            "This invitation was sent to a different email address. Sign in with that address.",
            403,
        )
    await set_tenant(session, org_id=inv.organization_id)
    members = MemberRepository(session, inv.organization_id)
    member = await members.by_user(user.id)
    if member is None:
        member = members.add(OrganizationMember(user_id=user.id, role=inv.role))
    inv.accepted_at = now()
    inv.accepted_by_user_id = user.id
    # The link went to this inbox, so the address is proven.
    user.email_verified_at = user.email_verified_at or now()
    try:
        await session.flush()
    except IntegrityError as e:  # accepted twice concurrently
        raise AppError("invitation_accepted", "This invitation is accepted", 409) from e
    audit.record(
        session, action=INVITATION_ACCEPTED, entity_type="invitation", entity_id=inv.id,
        organization_id=inv.organization_id, actor_user_id=user.id,
        after={"role": member.role}, request=request,
    )  # fmt: skip
    await session.commit()
    return _member_out(member, user)
