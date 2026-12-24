"""The sweep of outbound deliveries does not pile up jobs while the slow worker is busy."""

from __future__ import annotations

import asyncio
import contextlib
import os
import uuid
from typing import Any

import pytest
from redis import Redis

from app.common.tasks import SLOW_QUEUE
from app.core.settings import ApiSettings
from app.modules.integrations.delivery import LEASE_S
from worker.celery_app import celery_app
from worker.tasks import deliveries


def test_sweep_waits_for_a_busy_worker_and_its_jobs_expire(monkeypatch: pytest.MonkeyPatch) -> None:
    redis_url = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/14")
    settings = ApiSettings().model_copy(update={"redis_url": redis_url})
    due = [(uuid.uuid4(), uuid.uuid4())]
    sent: list[dict[str, Any]] = []

    @contextlib.asynccontextmanager
    async def database(_settings: ApiSettings) -> Any:
        yield None

    async def claim(_sm: Any) -> list[tuple[uuid.UUID, uuid.UUID]]:
        return due

    monkeypatch.setattr(deliveries, "database", database)
    monkeypatch.setattr(deliveries, "claim", claim)
    monkeypatch.setattr(
        celery_app, "send_task", lambda name, **kw: sent.append({"name": name, **kw})
    )
    line = f"{SLOW_QUEUE}-test-{uuid.uuid4()}"
    monkeypatch.setattr(deliveries, "SLOW_QUEUE", line)
    with Redis.from_url(redis_url) as redis:
        try:
            assert asyncio.run(deliveries.run_sweep(settings)) == 1
            assert sent[0]["name"] == "deliveries.deliver"
            assert sent[0]["expires"] == LEASE_S
            redis.rpush(line, *["job"] * deliveries.MAX_WAITING)
            assert asyncio.run(deliveries.run_sweep(settings)) == 0
            assert len(sent) == 1
        finally:
            redis.delete(line)
