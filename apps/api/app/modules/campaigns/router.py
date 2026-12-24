"""/campaigns: CRUD, preflight, and lifecycle actions. Launch returns at once (202); the
dispatcher places the calls."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.deps import Manager, SessionDep, SettingsDep, Viewer
from app.common import idempotency
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.modules.campaigns import service
from app.modules.campaigns.models import Campaign
from app.modules.campaigns.results import CampaignResults, campaign_results, overview
from app.modules.campaigns.schemas import (
    CampaignCreate,
    CampaignOut,
    CampaignSummary,
    CampaignUpdate,
    LaunchResult,
    Preflight,
    Result,
    ScheduleRequest,
    StopRequest,
)
from app.modules.campaigns.waiting import why_waiting
from app.modules.compliance.dnd import DndChecker, FailClosedDnd

router = APIRouter(prefix="/campaigns", tags=["campaigns"])
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key", max_length=200)]


def get_dnd(request: Request) -> DndChecker:
    dnd: DndChecker = getattr(request.app.state, "dnd", None) or FailClosedDnd()
    return dnd


DndDep = Annotated[DndChecker, Depends(get_dnd)]


@router.get("", response_model=Page[CampaignSummary])
async def list_campaigns(
    ctx: Viewer,
    session: SessionDep,
    paging: Annotated[PageParams, Depends(page_params)],
    status: Annotated[
        Literal["draft", "scheduled", "running", "paused", "stopping", "stopped", "completed"]
        | None,
        Query(),
    ] = None,
) -> Page[CampaignSummary]:
    stmt = select(Campaign).where(
        Campaign.organization_id == ctx.organization_id,
        Campaign.deleted_at.is_(None),
        Campaign.kind == "list",  # instant-lead campaigns live on their agent's page
    )
    if status:
        stmt = stmt.where(Campaign.status == status)
    stmt = apply_keyset(stmt, paging, Campaign.created_at, Campaign.id, descending=True)
    rows = list((await session.execute(stmt)).scalars())
    page, cursor = split_page(rows, paging, lambda c: (c.created_at, c.id))
    return Page(items=await service.summaries(session, page), next_cursor=cursor)


@router.post("", response_model=CampaignOut, status_code=201)
async def create_campaign(
    body: CampaignCreate, ctx: Manager, session: SessionDep, request: Request
) -> CampaignOut:
    c = await service.create_campaign(session, ctx, body, request)
    await session.commit()
    await session.refresh(c)
    return await service.campaign_out(session, c)


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign(
    campaign_id: uuid.UUID, ctx: Viewer, session: SessionDep, settings: SettingsDep
) -> CampaignOut:
    c = await service.get_campaign(session, ctx, campaign_id)
    out = await service.campaign_out(session, c)
    out.results, jobs = await overview(session, c.id)
    out.progress = out.progress.model_copy(
        update={"total": sum(jobs.values())}
        | {k: jobs.get(k, 0) for k in ("queued", "active", "done", "blocked", "cancelled")}
    )
    out.waiting = await why_waiting(session, settings, c, datetime.now(UTC))
    return out


@router.get("/{campaign_id}/results", response_model=CampaignResults)
async def get_results(
    campaign_id: uuid.UUID,
    ctx: Viewer,
    session: SessionDep,
    result: Result | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CampaignResults:
    """What came of it, person by person."""
    c = await service.get_campaign(session, ctx, campaign_id)
    return await campaign_results(session, c.id, result, page, page_size)


@router.patch("/{campaign_id}", response_model=CampaignOut)
async def update_campaign(
    campaign_id: uuid.UUID,
    body: CampaignUpdate,
    ctx: Manager,
    session: SessionDep,
    request: Request,
) -> CampaignOut:
    c = await service.get_campaign(session, ctx, campaign_id, lock=True)
    await service.update_campaign(session, ctx, c, body, request)
    await session.commit()
    await session.refresh(c)
    return await service.campaign_out(session, c)


@router.delete("/{campaign_id}", status_code=204)
async def delete_campaign(
    campaign_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> Response:
    c = await service.get_campaign(session, ctx, campaign_id, lock=True)
    await service.delete_campaign(session, ctx, c, request)
    await session.commit()
    return Response(status_code=204)


@router.get("/{campaign_id}/preflight", response_model=Preflight)
async def preflight(
    campaign_id: uuid.UUID, ctx: Viewer, session: SessionDep, settings: SettingsDep, dnd: DndDep
) -> Preflight:
    c = await service.get_campaign(session, ctx, campaign_id)
    return await service.preflight(session, c, settings, dnd)


async def _launch(
    campaign_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
    key: str | None,
    body: dict[str, Any],
    scope: str,
) -> Any:
    claimed = None
    if key:
        claimed, replay = await idempotency.claim(
            session, ctx.organization_id, f"{scope}:{campaign_id}", key, body
        )
        if replay:
            return JSONResponse(claimed.response_body, status_code=claimed.response_status or 200)
    c = await service.get_campaign(session, ctx, campaign_id, lock=True)
    jobs = await service.launch(session, ctx, c, settings, request, start_at=body.get("start_at"))
    await session.flush()
    await session.refresh(c)
    result = LaunchResult(campaign=await service.campaign_out(session, c), jobs_created=jobs)
    idempotency.store(claimed, 202, result.model_dump(mode="json"))
    await session.commit()
    return JSONResponse(result.model_dump(mode="json"), status_code=202)


@router.post("/{campaign_id}/start", response_model=LaunchResult, status_code=202)
async def start(
    campaign_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
    idempotency_key: IdemKey = None,
) -> Any:
    """Validate and create every job now; returns immediately. Starting twice creates nothing:
    the second call is a 409 (or, with the same Idempotency-Key, the first response again)."""
    return await _launch(
        campaign_id, ctx, session, settings, request, idempotency_key, {}, "campaign.start"
    )


@router.post("/{campaign_id}/schedule", response_model=LaunchResult, status_code=202)
async def schedule(
    campaign_id: uuid.UUID,
    body: ScheduleRequest,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
    idempotency_key: IdemKey = None,
) -> Any:
    """Like start, but the dispatcher waits until start_at. Jobs are created now."""
    return await _launch(
        campaign_id,
        ctx,
        session,
        settings,
        request,
        idempotency_key,
        {"start_at": body.start_at},
        "campaign.schedule",
    )


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
async def pause(
    campaign_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> CampaignOut:
    c = await service.get_campaign(session, ctx, campaign_id, lock=True)
    await service.pause(session, ctx, c, request)
    await session.commit()
    await session.refresh(c)
    return await service.campaign_out(session, c)


@router.post("/{campaign_id}/resume", response_model=CampaignOut)
async def resume(
    campaign_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> CampaignOut:
    c = await service.get_campaign(session, ctx, campaign_id, lock=True)
    await service.resume(session, ctx, c, request)
    await session.commit()
    await session.refresh(c)
    return await service.campaign_out(session, c)


@router.post("/{campaign_id}/stop", response_model=CampaignOut)
async def stop(
    campaign_id: uuid.UUID,
    body: StopRequest,
    ctx: Manager,
    session: SessionDep,
    request: Request,
) -> CampaignOut:
    c = await service.get_campaign(session, ctx, campaign_id, lock=True)
    await service.stop(session, ctx, c, body.reason, request)
    await session.commit()
    await session.refresh(c)
    return await service.campaign_out(session, c)


@router.post("/{campaign_id}/duplicate", response_model=CampaignOut, status_code=201)
async def duplicate(
    campaign_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> CampaignOut:
    c = await service.get_campaign(session, ctx, campaign_id)
    copy = await service.duplicate_campaign(session, ctx, c, request)
    await session.commit()
    await session.refresh(copy)
    return await service.campaign_out(session, copy)
