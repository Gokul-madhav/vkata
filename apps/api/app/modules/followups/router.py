"""Follow-ups API (Phase 8).

- GET   /followups                     viewer+: filter by status, kind, assignee, due
- PATCH /followups/{id}                agent+: status, assignee, due date, priority, notes
- POST  /followups/{id}/callback       manager+: schedule a callback call (compliance gate
                                       and calling window apply when it is dialled)
- GET   /followups/assignees           viewer+: members who can be assigned
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.api.deps import Manager, OrgContext, SessionDep, Viewer, require_role
from app.common.phones import mask
from app.core.errors import AppError
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.auth.models import User
from app.modules.calls.models import Call
from app.modules.campaigns.models import Campaign
from app.modules.contacts.models import Contact
from app.modules.conversations.models import (
    FOLLOWUP_KINDS,
    FOLLOWUP_STATUSES,
    FollowUpTask,
)
from app.modules.followups.service import check_assignee, schedule_callback
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization

router = APIRouter(tags=["followups"])
AgentPlus = Annotated[OrgContext, Depends(require_role(Role.AGENT))]

Status = Literal["open", "done", "cancelled"]
Priority = Literal["low", "normal", "high"]


class FollowUpItem(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    priority: str
    details: str
    requested_time: str | None
    notes: str
    source: str
    due_at: datetime | None
    assigned_to: uuid.UUID | None
    assignee_name: str | None
    call_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    contact_name: str | None
    to_masked: str | None
    campaign_id: uuid.UUID | None
    campaign_name: str | None
    callback_at: datetime | None
    callback_call_id: uuid.UUID | None
    callback_status: str | None
    created_at: datetime


class FollowUpPage(BaseModel):
    items: list[FollowUpItem]
    total: int
    page: int
    page_size: int


class FollowUpPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status | None = None
    assigned_to: uuid.UUID | None = None
    due_at: datetime | None = None
    priority: Priority | None = None
    notes: str | None = Field(default=None, max_length=4000)


class CallbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: datetime


class Assignee(BaseModel):
    user_id: uuid.UUID
    name: str
    role: str


async def _items(session: SessionDep, tasks: list[FollowUpTask]) -> list[FollowUpItem]:
    out = []
    for t in tasks:
        call = await session.get(Call, t.call_id) if t.call_id else None
        contact = await session.get(Contact, t.contact_id) if t.contact_id else None
        campaign = (
            await session.get(Campaign, call.campaign_id) if call and call.campaign_id else None
        )
        user = await session.get(User, t.assigned_to) if t.assigned_to else None
        cb = await session.get(Call, t.callback_call_id) if t.callback_call_id else None
        out.append(
            FollowUpItem(
                id=t.id,
                kind=t.kind,
                status=t.status,
                priority=t.priority,
                details=t.details,
                requested_time=t.requested_time,
                notes=t.notes,
                source=t.source,
                due_at=t.due_at,
                assigned_to=t.assigned_to,
                assignee_name=user.full_name if user else None,
                call_id=t.call_id,
                contact_id=t.contact_id,
                contact_name=(contact.name or None) if contact else None,
                to_masked=mask(call.to_e164) if call else None,
                campaign_id=campaign.id if campaign else None,
                campaign_name=campaign.name if campaign else None,
                callback_at=t.callback_at,
                callback_call_id=t.callback_call_id,
                callback_status=cb.status if cb else None,
                created_at=t.created_at,
            )
        )
    return out


async def _task(session: SessionDep, ctx: OrgContext, task_id: uuid.UUID) -> FollowUpTask:
    t = await session.get(FollowUpTask, task_id, with_for_update=True)
    if t is None or t.organization_id != ctx.organization_id:
        raise AppError("followup_not_found", "Follow-up not found", 404)
    return t


@router.get("/followups", response_model=FollowUpPage)
async def list_followups(
    ctx: Viewer,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=20)] = "open",
    kind: Annotated[str | None, Query(max_length=30)] = None,
    assigned: Annotated[str | None, Query(pattern=r"^(me|none|[0-9a-f-]{36})$")] = None,
    due: Annotated[str | None, Query(pattern=r"^(overdue|today|week|none)$")] = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> FollowUpPage:
    cond = [FollowUpTask.organization_id == ctx.organization_id]
    if status and status != "all":
        if status not in FOLLOWUP_STATUSES:
            raise AppError("invalid_filter", f"status must be one of {FOLLOWUP_STATUSES}", 422)
        cond.append(FollowUpTask.status == status)
    if kind:
        if kind not in FOLLOWUP_KINDS:
            raise AppError("invalid_filter", f"kind must be one of {FOLLOWUP_KINDS}", 422)
        cond.append(FollowUpTask.kind == kind)
    if assigned == "me":
        cond.append(FollowUpTask.assigned_to == ctx.user.id)
    elif assigned == "none":
        cond.append(FollowUpTask.assigned_to.is_(None))
    elif assigned:
        cond.append(FollowUpTask.assigned_to == uuid.UUID(assigned))
    if due:
        now = datetime.now(UTC)
        org = await session.get(Organization, ctx.organization_id)
        zone = ZoneInfo(org.timezone if org else "Asia/Kolkata")
        today = datetime.combine(now.astimezone(zone).date(), time.min, zone)
        if due == "overdue":
            cond.append(FollowUpTask.due_at < now)
        elif due == "today":
            cond += [FollowUpTask.due_at >= today, FollowUpTask.due_at < today + timedelta(days=1)]
        elif due == "week":
            cond += [FollowUpTask.due_at >= today, FollowUpTask.due_at < today + timedelta(days=7)]
        else:
            cond.append(FollowUpTask.due_at.is_(None))
    total = int(
        await session.scalar(select(func.count()).select_from(FollowUpTask).where(*cond)) or 0
    )
    rows = (
        (
            await session.execute(
                select(FollowUpTask)
                .where(*cond)
                # Overdue and soonest first; undated last; then newest.
                .order_by(
                    FollowUpTask.due_at.asc().nulls_last(),
                    FollowUpTask.created_at.desc(),
                    FollowUpTask.id,
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return FollowUpPage(
        items=await _items(session, list(rows)), total=total, page=page, page_size=page_size
    )


@router.get("/followups/assignees", response_model=list[Assignee])
async def assignees(ctx: Viewer, session: SessionDep) -> list[Assignee]:
    rows = await session.execute(
        select(User.id, User.full_name, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            OrganizationMember.organization_id == ctx.organization_id,
            or_(*[OrganizationMember.role == r.value for r in Role if r.at_least(Role.AGENT)]),
        )
        .order_by(User.full_name)
    )
    return [Assignee(user_id=u, name=n, role=r) for u, n, r in rows.all()]


@router.patch("/followups/{task_id}", response_model=FollowUpItem)
async def update_followup(
    task_id: uuid.UUID, body: FollowUpPatch, ctx: AgentPlus, session: SessionDep, request: Request
) -> FollowUpItem:
    t = await _task(session, ctx, task_id)
    changed = body.model_fields_set
    before = {f: str(getattr(t, f)) for f in changed if f != "notes"}
    if "assigned_to" in changed and body.assigned_to is not None:
        await check_assignee(session, ctx.organization_id, body.assigned_to)
    for f in changed:
        value = getattr(body, f)
        if f in ("status", "priority") and value is None:
            raise AppError("invalid_value", f"{f} can't be empty", 422)
        setattr(t, f, value if f != "notes" else (value or ""))
    if body.status == "cancelled" and t.callback_call_id:
        cb = await session.get(Call, t.callback_call_id)
        if cb is not None and cb.status == "queued":
            raise AppError(
                "callback_pending",
                "A callback is still queued for this follow-up; cancel it from the campaign.",
                409,
            )
    t.updated_at = datetime.now(UTC)
    record(
        session,
        action=actions.FOLLOWUP_UPDATED,
        entity_type="followup",
        entity_id=t.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before=before,
        # Notes are free text about the caller: only say they changed.
        after={f: ("…" if f == "notes" else str(getattr(t, f))) for f in changed},
        request=request,
    )
    await session.commit()
    return (await _items(session, [t]))[0]


@router.post("/followups/{task_id}/callback", response_model=FollowUpItem)
async def callback(
    task_id: uuid.UUID, body: CallbackIn, ctx: Manager, session: SessionDep, request: Request
) -> FollowUpItem:
    t = await _task(session, ctx, task_id)
    call = await schedule_callback(session, t, body.at)
    record(
        session,
        action=actions.FOLLOWUP_CALLBACK_SCHEDULED,
        entity_type="followup",
        entity_id=t.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"at": body.at.isoformat(), "call_id": str(call.id)},
        request=request,
    )
    await session.commit()
    return (await _items(session, [t]))[0]
