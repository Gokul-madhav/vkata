"""Org compliance profile, calling numbers, and the adapters from rows to gate inputs."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.common.phones import InvalidPhone, classify_calling_number, mask
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.compliance import gate
from app.modules.compliance.models import OrgComplianceProfile, PhoneNumber
from app.modules.compliance.schemas import NumberCreate, NumberOut, NumberUpdate, ProfileUpdate


def policy(settings: ApiSettings) -> gate.Policy:
    return gate.Policy(
        window_start=settings.calling_window_start,
        window_end=settings.calling_window_end,
        allow_landline_commercial=settings.allow_landline_commercial,
        require_dlt_consent_registration=settings.require_dlt_consent_registration,
    )


def gate_profile(row: OrgComplianceProfile | None) -> gate.Profile | None:
    if row is None:
        return None
    return gate.Profile(
        kyc_status=row.kyc_status,
        a2p_declaration_status=row.a2p_declaration_status,
        dlt_pe_id=row.dlt_pe_id,
        is_bfsi=row.is_bfsi,
        calling_window_start=row.calling_window_start,
        calling_window_end=row.calling_window_end,
    )


def gate_number(row: PhoneNumber | None) -> gate.Number | None:
    if row is None:
        return None
    return gate.Number(
        series=row.series,
        status=row.status,
        a2p_declared=row.a2p_declared,
        dlt_header_status=row.dlt_header_status,
    )


async def get_profile(session: AsyncSession, org_id: uuid.UUID) -> OrgComplianceProfile | None:
    return await session.get(OrgComplianceProfile, org_id)


def _profile_dict(row: OrgComplianceProfile | None) -> dict[str, Any]:
    """JSON-safe snapshot for the audit log (dates and times as ISO strings)."""
    if row is None:
        return {}
    snapshot: dict[str, Any] = {}
    for key in ProfileUpdate.model_fields:
        value = getattr(row, key)
        snapshot[key] = value.isoformat() if hasattr(value, "isoformat") else value
    return snapshot


async def put_profile(
    session: AsyncSession, ctx: OrgContext, body: ProfileUpdate, request: Request
) -> OrgComplianceProfile:
    row = (
        await session.execute(
            select(OrgComplianceProfile)
            .where(OrgComplianceProfile.organization_id == ctx.organization_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    before = _profile_dict(row)
    if row is None:
        row = OrgComplianceProfile(organization_id=ctx.organization_id)
        session.add(row)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    if not body.is_bfsi:
        row.bfsi_regulator = None
    row.updated_by = ctx.user.id
    await session.flush()
    after = _profile_dict(row)
    record(
        session,
        action=actions.COMPLIANCE_PROFILE_UPDATED,
        entity_type="org_compliance_profile",
        entity_id=ctx.organization_id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={k: v for k, v in before.items() if after.get(k) != v},
        after={k: v for k, v in after.items() if before.get(k) != v},
        request=request,
    )
    return row


def number_out(row: PhoneNumber) -> NumberOut:
    return NumberOut(
        id=row.id,
        e164=row.e164,
        label=row.label,
        provider=row.provider,
        series=row.series,
        allowed_categories=sorted(gate.SERIES_CATEGORIES.get(row.series, frozenset())),
        dlt_header_status=row.dlt_header_status,  # type: ignore[arg-type]
        a2p_declared=row.a2p_declared,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
    )


async def get_number(
    session: AsyncSession, ctx: OrgContext, number_id: uuid.UUID, *, lock: bool = False
) -> PhoneNumber:
    stmt = select(PhoneNumber).where(
        PhoneNumber.id == number_id, PhoneNumber.organization_id == ctx.organization_id
    )
    row = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if row is None:
        raise AppError("phone_number_not_found", "Calling number not found", 404)
    return row


async def create_number(
    session: AsyncSession,
    ctx: OrgContext,
    body: NumberCreate,
    settings: ApiSettings,
    request: Request,
) -> PhoneNumber:
    try:
        e164, series = classify_calling_number(body.number)
    except InvalidPhone as e:
        raise AppError("invalid_phone", str(e), 422, {"field": "number"}) from e
    if series == "other":
        raise AppError(
            "number_series_not_allowed",
            "Use a 140, 1600 or 1601 series number or an Indian landline. "
            "Mobile and foreign numbers cannot place business calls.",
            422,
            {"field": "number"},
        )
    header = body.dlt_header_status
    if series == "landline":
        header = "not_required"
    elif header in (None, "not_required"):
        header = "pending"
    row = PhoneNumber(
        organization_id=ctx.organization_id,
        e164=e164,
        label=body.label.strip(),
        provider=settings.telephony_provider,
        series=series,
        dlt_header_status=header,
        a2p_declared=body.a2p_declared,
        created_by=ctx.user.id,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError as e:
        raise AppError(
            "phone_number_exists", "This calling number is already registered", 409
        ) from e
    record(
        session,
        action=actions.PHONE_NUMBER_CREATED,
        entity_type="phone_number",
        entity_id=row.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"number": mask(e164), "series": series, "a2p_declared": row.a2p_declared},
        request=request,
    )
    return row


async def update_number(
    session: AsyncSession, ctx: OrgContext, row: PhoneNumber, body: NumberUpdate, request: Request
) -> PhoneNumber:
    changes = body.model_dump(exclude_none=True)
    if row.series == "landline":
        changes.pop("dlt_header_status", None)  # landlines have no DLT header
    elif changes.get("dlt_header_status") == "not_required":
        raise AppError("invalid_header_status", "DLT headers are required for this series", 422)
    before = {k: getattr(row, k) for k in changes}
    for key, value in changes.items():
        setattr(row, key, value.strip() if isinstance(value, str) and key == "label" else value)
    if "status" in changes:
        # A switched-off number stops answering incoming calls at once (and starts again
        # when switched back on).
        from app.modules.inbound.service import sync_routes  # noqa: PLC0415  (import cycle)

        await session.flush()
        await sync_routes(session, ctx.organization_id)
    record(
        session,
        action=actions.PHONE_NUMBER_UPDATED,
        entity_type="phone_number",
        entity_id=row.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before=before,
        after=changes,
        request=request,
    )
    return row
