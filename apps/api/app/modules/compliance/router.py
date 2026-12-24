"""/compliance (org profile, reference data) and /phone-numbers (calling numbers)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from app.api.deps import Admin, EmailDep, SessionDep, SettingsDep, Viewer
from app.modules.compliance import service
from app.modules.compliance.dnd import CONTENT_CATEGORIES
from app.modules.compliance.gate import MESSAGES, SERIES_CATEGORIES
from app.modules.compliance.models import PhoneNumber
from app.modules.compliance.schemas import (
    ContentCategory,
    NumberCreate,
    NumberOut,
    NumberUpdate,
    ProfileOut,
    ProfileUpdate,
)
from app.modules.platform_admin.emails import documents_wait, number_waits, tell_admins

router = APIRouter(tags=["compliance"])


@router.get("/compliance/profile", response_model=ProfileOut)
async def get_profile(ctx: Viewer, session: SessionDep) -> ProfileOut:
    row = await service.get_profile(session, ctx.organization_id)
    return ProfileOut.model_validate(row) if row is not None else ProfileOut()


@router.put("/compliance/profile", response_model=ProfileOut)
async def put_profile(
    body: ProfileUpdate,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    sender: EmailDep,
    request: Request,
) -> ProfileOut:
    row = await service.put_profile(
        session, ctx, body, request, reviewed_by_platform=bool(settings.platform_admin_set)
    )
    # One email per round: until the admins answer, more changes don't send another.
    news = None
    if row.kyc_status == "submitted" and row.admins_told_at is None:
        row.admins_told_at = datetime.now(UTC)
        news = await documents_wait(session, ctx.organization_id)
    await session.commit()
    await session.refresh(row)
    out = ProfileOut.model_validate(row)
    await tell_admins(sender, settings, news)
    return out


@router.get("/compliance/reference")
async def reference(_: Viewer, settings: SettingsDep) -> dict[str, Any]:
    """What the UI needs to explain the rules: categories, series, reasons, platform limits."""
    return {
        "content_categories": [
            ContentCategory(key=k, code=code, label=label).model_dump()
            for k, (code, label) in CONTENT_CATEGORIES.items()
        ],
        "series": {k: sorted(v) for k, v in SERIES_CATEGORIES.items()},
        "reasons": {r.value: m for r, m in MESSAGES.items()},
        "platform_window": {
            "start": settings.calling_window_start.isoformat(timespec="minutes"),
            "end": settings.calling_window_end.isoformat(timespec="minutes"),
        },
        "consent_validity": {
            "promotional_days": settings.consent_validity_promotional_days,
            "service_days": settings.consent_validity_service_days,
            "transactional_minutes": settings.consent_validity_transactional_minutes,
        },
        "allow_landline_commercial": settings.allow_landline_commercial,
        "require_dlt_consent_registration": settings.require_dlt_consent_registration,
        "dnd_mode": settings.dnd_mode,
        # KYC and DLT headers are approved by the Vakta team (a platform admin is set up).
        "platform_review": bool(settings.platform_admin_set),
    }


@router.get("/phone-numbers", response_model=list[NumberOut])
async def list_numbers(ctx: Viewer, session: SessionDep) -> list[NumberOut]:
    rows = (
        await session.execute(
            select(PhoneNumber)
            .where(PhoneNumber.organization_id == ctx.organization_id)
            .order_by(PhoneNumber.created_at)
        )
    ).scalars()
    return [service.number_out(r) for r in rows]


@router.post("/phone-numbers", response_model=NumberOut, status_code=201)
async def create_number(
    body: NumberCreate,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    sender: EmailDep,
    request: Request,
) -> NumberOut:
    row = await service.create_number(
        session, ctx, body, settings, request,
        reviewed_by_platform=bool(settings.platform_admin_set),
    )  # fmt: skip
    news = None
    if row.dlt_header_status == "pending":
        news = await number_waits(session, ctx.organization_id, row.e164)
    await session.commit()
    await session.refresh(row)
    await tell_admins(sender, settings, news)
    return service.number_out(row)


@router.patch("/phone-numbers/{number_id}", response_model=NumberOut)
async def update_number(
    number_id: uuid.UUID,
    body: NumberUpdate,
    ctx: Admin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> NumberOut:
    row = await service.get_number(session, ctx, number_id, lock=True)
    await service.update_number(
        session, ctx, row, body, request, reviewed_by_platform=bool(settings.platform_admin_set)
    )
    await session.commit()
    await session.refresh(row)
    return service.number_out(row)


@router.delete("/phone-numbers/{number_id}", status_code=204)
async def remove_number(
    number_id: uuid.UUID, ctx: Admin, session: SessionDep, request: Request
) -> Response:
    """Unlink the number from this business (it can then be added to another one)."""
    row = await service.get_number(session, ctx, number_id, lock=True)
    await service.remove_number(session, ctx, row, request)
    await session.commit()
    return Response(status_code=204)
