"""GET /api/v1/system/status: what the web status page shows.

The browser talks only to the api; the api checks the voice-engine over the private network,
so the voice-engine never needs CORS or a public HTTP surface for this.
"""

from __future__ import annotations

import time
from typing import Literal

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.api.ops import API_VERSION, readiness
from shared_schemas.health import DependencyCheck, ReadyOut

router = APIRouter(prefix="/system", tags=["system"])


class ServiceStatus(BaseModel):
    name: str
    status: Literal["ok", "error"]
    version: str | None = None
    checks: list[DependencyCheck] = []
    latency_ms: float | None = None
    detail: str | None = None


class SystemStatusOut(BaseModel):
    status: Literal["ok", "degraded"]
    services: list[ServiceStatus]


async def _voice_engine(request: Request) -> ServiceStatus:
    http: httpx.AsyncClient = request.app.state.http
    base = request.app.state.settings.voice_engine_internal_url.rstrip("/")
    started = time.perf_counter()
    try:
        health = (await http.get(f"{base}/health")).raise_for_status().json()
        ready_resp = await http.get(f"{base}/ready")
        ready = ReadyOut.model_validate(ready_resp.json())
    except (httpx.HTTPError, ValueError) as e:
        return ServiceStatus(name="voice-engine", status="error", detail=type(e).__name__)
    return ServiceStatus(
        name="voice-engine",
        status="ok" if ready_resp.status_code == 200 and ready.status == "ok" else "error",
        version=health.get("version"),
        checks=ready.checks,
        latency_ms=round((time.perf_counter() - started) * 1000, 1),
    )


@router.get("/status", response_model=SystemStatusOut)
async def system_status(request: Request) -> SystemStatusOut:
    api_ready = await readiness(request)
    services = [
        ServiceStatus(
            name="api", status=api_ready.status, version=API_VERSION, checks=api_ready.checks
        ),
        await _voice_engine(request),
    ]
    overall: Literal["ok", "degraded"] = (
        "ok" if all(s.status == "ok" for s in services) else "degraded"
    )
    return SystemStatusOut(status=overall, services=services)
