from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.api.deps import Admin, CurrentUser, SessionDep, Viewer
from app.core.errors import AppError
from app.modules.audit import service as audit
from app.modules.audit.actions import ORG_UPDATED
from app.modules.organizations.models import Organization
from app.modules.organizations.schemas import OrgCreate, OrgOut, OrgUpdate
from app.modules.organizations.service import create_organization

router = APIRouter(prefix="/orgs", tags=["organizations"])


async def _load(session: SessionDep, org_id: object) -> Organization:
    org = await session.get(Organization, org_id)
    if org is None:  # membership exists, so this means the org was deleted meanwhile
        raise AppError("org_not_found", "Organization not found", 404)
    return org


@router.post("", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create_org(
    body: OrgCreate, user: CurrentUser, session: SessionDep, request: Request
) -> Organization:
    org, _ = await create_organization(
        session, owner=user, name=body.name, timezone=body.timezone, request=request
    )
    await session.commit()
    return org


@router.get("/current", response_model=OrgOut)
async def get_current_org(ctx: Viewer, session: SessionDep) -> Organization:
    return await _load(session, ctx.organization_id)


@router.patch("/current", response_model=OrgOut)
async def update_current_org(
    body: OrgUpdate, ctx: Admin, session: SessionDep, request: Request
) -> Organization:
    org = await _load(session, ctx.organization_id)
    changes = body.model_dump(exclude_none=True)
    before = {k: getattr(org, k) for k in changes}
    for k, v in changes.items():
        setattr(org, k, v)
    if changes:
        audit.record(
            session,
            action=ORG_UPDATED,
            entity_type="organization",
            entity_id=org.id,
            organization_id=org.id,
            actor_user_id=ctx.user.id,
            before=before,
            after=changes,
            request=request,
        )
        await session.commit()
        await session.refresh(org)
    return org
