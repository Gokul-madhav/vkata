"""Analytics API (Phase 8). Viewer and above; one org only (RLS + explicit filter)."""

from __future__ import annotations

import dataclasses
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, Viewer
from app.modules.analytics.filters import CallFilters, call_filters
from app.modules.analytics.service import summary
from app.modules.organizations.models import Organization

router = APIRouter(tags=["analytics"])


@router.get("/analytics/summary")
async def analytics_summary(
    ctx: Viewer,
    session: SessionDep,
    filters: Annotated[CallFilters, Depends(call_filters)],
    bucket: Literal["day", "week", "month"] = "day",
) -> dict[str, Any]:
    """Every metric of master prompt 5I for the filtered calls, in the org's time zone."""
    org = await session.get(Organization, ctx.organization_id)
    f = dataclasses.replace(filters, tz=org.timezone if org else filters.tz)
    return await summary(session, ctx.organization_id, f, bucket=bucket)
