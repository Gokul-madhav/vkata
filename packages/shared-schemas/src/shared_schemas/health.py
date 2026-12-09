"""Health (liveness) and readiness response contracts, identical across services."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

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
