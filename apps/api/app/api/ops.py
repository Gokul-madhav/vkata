"""Liveness and readiness (not versioned; used by Docker, the ALB and ECS)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from importlib.metadata import version

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from shared_schemas.health import CheckStatus, DependencyCheck, HealthOut, ReadyOut

router = APIRouter(tags=["ops"])
API_VERSION = version("vkata-api")


async def timed_check(
    name: str, probe: Callable[[], Awaitable[object]], timeout_s: float
) -> DependencyCheck:
    started = time.perf_counter()
    try:
        await asyncio.wait_for(probe(), timeout=timeout_s)
    except Exception as e:  # any failure means "not ready"; report only the error class
        return DependencyCheck(name=name, status="error", detail=type(e).__name__)
    return DependencyCheck(
        name=name, status="ok", latency_ms=round((time.perf_counter() - started) * 1000, 1)
    )


async def readiness(request: Request) -> ReadyOut:
    state = request.app.state
    timeout = state.settings.ready_timeout_s

    async def postgres() -> None:
        async with state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def redis() -> None:
        await state.redis.ping()

    checks = list(
        await asyncio.gather(
            timed_check("postgres", postgres, timeout), timed_check("redis", redis, timeout)
        )
    )
    status: CheckStatus = "ok" if all(c.status == "ok" for c in checks) else "error"
    return ReadyOut(status=status, service="api", checks=checks)


@router.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(service="api", version=API_VERSION)


@router.get("/ready", response_model=ReadyOut, responses={503: {"model": ReadyOut}})
async def ready(request: Request, response: Response) -> ReadyOut:
    result = await readiness(request)
    if result.status != "ok":
        response.status_code = 503
    return result
