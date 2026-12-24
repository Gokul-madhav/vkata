from __future__ import annotations

import time

import pytest
from celery import Celery
from celery.beat import Scheduler
from redis import Redis

from shared_schemas.health import WORKER_HEARTBEAT_KEY
from shared_schemas.logging import reset_request_id, set_request_id
from worker.schedulers.beat import beat_schedule
from worker.settings import WorkerSettings
from worker.tasks.ping import ping


def test_ping_round_trips_through_redis(live_app: Celery) -> None:
    result = ping.delay("test").get(timeout=15)
    assert result["pong"] == "ok"
    assert result["source"] == "test"
    assert result["worker"]


def test_ping_from_beat_leaves_a_heartbeat(live_app: Celery) -> None:
    with Redis.from_url(live_app.conf.broker_url) as redis:
        redis.delete(WORKER_HEARTBEAT_KEY)
        ping.delay("manual").get(timeout=15)
        assert redis.get(WORKER_HEARTBEAT_KEY) is None  # proves nothing about beat
        ping.delay("beat").get(timeout=15)
        assert time.time() - int(redis.get(WORKER_HEARTBEAT_KEY)) < 30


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


def test_beat_never_waits_for_results(live_app: Celery, monkeypatch: pytest.MonkeyPatch) -> None:
    """One result subscription per sent task filled a buffer and hung beat for two minutes."""
    subscribed: list[str] = []
    sent: list[str] = []
    monkeypatch.setattr(live_app.backend, "on_task_call", lambda _p, i: subscribed.append(i))
    monkeypatch.setattr(
        live_app.amqp, "send_task_message", lambda _p, name, _m, **_: sent.append(name)
    )
    scheduler = Scheduler(live_app, lazy=True)
    for name, entry in live_app.conf.beat_schedule.items():
        scheduler.apply_async(scheduler.Entry(**entry, name=name, app=live_app), advance=False)
    assert sorted(sent) == sorted(e["task"] for e in live_app.conf.beat_schedule.values())
    assert subscribed == []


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
