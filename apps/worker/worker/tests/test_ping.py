from __future__ import annotations

import pytest
from celery import Celery

from shared_schemas.logging import reset_request_id, set_request_id
from worker.schedulers.beat import beat_schedule
from worker.settings import WorkerSettings
from worker.tasks.ping import ping


def test_ping_round_trips_through_redis(live_app: Celery) -> None:
    result = ping.delay("test").get(timeout=15)
    assert result["pong"] == "ok"
    assert result["source"] == "test"
    assert result["worker"]


def test_request_id_follows_the_task(live_app: Celery) -> None:
    token = set_request_id("req-from-api-123")
    try:
        async_result = ping.delay("test")
    finally:
        reset_request_id(token)
    assert async_result.get(timeout=15)["request_id"] == "req-from-api-123"


def test_task_without_caller_request_id_gets_one(live_app: Celery) -> None:
    result = ping.delay("test").get(timeout=15)
    assert result["request_id"]
    assert len(result["request_id"]) == 32


def test_beat_schedule_points_at_registered_task(live_app: Celery) -> None:
    schedule = beat_schedule(60)
    assert schedule["worker-heartbeat"]["task"] in live_app.tasks
    assert live_app.conf.beat_schedule["worker-heartbeat"]["task"] == "worker.ping"


def test_durable_delivery_settings(live_app: Celery) -> None:
    assert live_app.conf.task_acks_late is True
    assert live_app.conf.task_reject_on_worker_lost is True
    assert live_app.conf.worker_prefetch_multiplier == 1


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("CELERY_VISIBILITY_TIMEOUT_S", "7200")
    s = WorkerSettings()
    assert s.redis_url == "redis://redis:6379/0"
    assert s.celery_visibility_timeout_s == 7200
