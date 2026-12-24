"""Liveness and readiness (not versioned; used by Docker, the ALB and ECS)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from importlib.metadata import version

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text

from shared_schemas.health import (
    SLOW_HEARTBEAT_KEY,
    WORKER_HEARTBEAT_KEY,
    CheckStatus,
    DependencyCheck,
    HealthOut,
    ReadyOut,
)

log = logging.getLogger(__name__)
router = APIRouter(tags=["ops"])
API_VERSION = version("vkata-api")
SLOW_MAX_AGE_S = 3600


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


class AllHealthOut(BaseModel):
    status: CheckStatus


@router.head("/health/all", include_in_schema=False)  # what most monitors send
@router.get("/health/all", response_model=AllHealthOut, responses={503: {"model": AllHealthOut}})
async def health_all(request: Request, response: Response) -> AllHealthOut:
    """For an outside monitor (docs/runbooks/deploy.md): is every program working? Says only yes
    or no, because anybody can open it; which part is down is in the api's log. Never use it as
    a container health check: the api is healthy even when the voice engine is not."""
    state = request.app.state
    timeout = state.settings.ready_timeout_s

    async def jobs() -> None:
        last = await state.redis.get(WORKER_HEARTBEAT_KEY)
        if last is None or time.time() - int(last) > state.settings.heartbeat_max_age_s:
            raise RuntimeError("no recent heartbeat from beat and worker")

    async def slow_jobs() -> None:
        # Two long imports can keep this worker busy for 20 minutes: that is not "stopped".
        last = await state.redis.get(SLOW_HEARTBEAT_KEY)
        if last is None or time.time() - int(last) > SLOW_MAX_AGE_S:
            raise RuntimeError("no recent heartbeat from the worker for long jobs")

    async def voice() -> None:
        # Alive, not "ready": a full or draining voice engine is still working.
        base = state.settings.voice_engine_internal_url.rstrip("/")
        (await state.http.get(f"{base}/health")).raise_for_status()

    api, *others = await asyncio.gather(
        readiness(request),
        timed_check("worker and beat", jobs, timeout),
        timed_check("worker-slow", slow_jobs, timeout),
        timed_check("voice-engine", voice, timeout),
    )
    down = [c.name for c in [*api.checks, *others] if c.status != "ok"]
    if down:
        log.warning("not everything is working", extra={"down": ", ".join(down)})
        response.status_code = 503
    return AllHealthOut(status="error" if down else "ok")
