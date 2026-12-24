"""Health (liveness) and readiness response contracts, identical across services."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# Unix time of the last job that went beat -> Redis -> worker (worker.ping writes, the api reads).
WORKER_HEARTBEAT_KEY = "vakta:worker:heartbeat"
SLOW_HEARTBEAT_KEY = "vakta:worker:heartbeat:slow"  # the worker for long jobs

CheckStatus = Literal["ok", "error"]


class HealthOut(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str


class DependencyCheck(BaseModel):
    name: str
    status: CheckStatus
    latency_ms: float | None = None
    detail: str | None = Field(default=None, description="Error class only, never secrets")


class ReadyOut(BaseModel):
    status: CheckStatus
    service: str
    checks: list[DependencyCheck]
