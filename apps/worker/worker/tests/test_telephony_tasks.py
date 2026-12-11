"""Phase 5 task wiring: webhook processing enqueues its follow-ups after commit; the recording
copy retries with backoff; reconciliation runs the api code with the configured provider."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from celery.exceptions import Retry

from app.core.settings import ApiSettings
from app.modules.telephony.processing import FETCH_RECORDING, FollowUp
from app.modules.telephony.recordings import backoff_s
from worker.celery_app import celery_app
from worker.tasks import telephony


def test_follow_ups_are_sent_as_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(celery_app, "send_task", lambda name, args: sent.append((name, args)))
    telephony.enqueue([FollowUp(FETCH_RECORDING, ("org", "rec"))])
    assert sent == [(FETCH_RECORDING, ["org", "rec"])]


def test_fetch_recording_retries_with_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake(*_: Any) -> tuple[str, int]:
        return "retry", 2

    monkeypatch.setattr(telephony, "run_fetch_recording", fake)
    countdowns: list[int] = []

    def retry(**kwargs: Any) -> Retry:
        countdowns.append(kwargs["countdown"])
        return Retry()

    monkeypatch.setattr(telephony.fetch_recording_task, "retry", retry)
    with pytest.raises(Retry):
        telephony.fetch_recording_task.run(str(uuid.uuid4()), str(uuid.uuid4()))
    assert countdowns == [backoff_s(2)] == [60]


def test_reconcile_task_reports_stats(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake(settings: ApiSettings) -> dict[str, int]:
        return {"checked": 1, "settled": 1}

    monkeypatch.setattr(telephony, "run_reconcile", fake)
    assert telephony.reconcile.run() == {"checked": 1, "settled": 1}


def test_process_webhook_retries_a_database_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_: Any) -> int:
        raise ConnectionError("database restarting")

    monkeypatch.setattr(telephony, "run_process_webhook", broken)
    countdowns: list[int] = []

    def retry(**kwargs: Any) -> Retry:
        countdowns.append(kwargs["countdown"])
        return Retry()

    monkeypatch.setattr(telephony.process_webhook_task, "retry", retry)
    with pytest.raises(Retry):
        telephony.process_webhook_task.run(str(uuid.uuid4()), str(uuid.uuid4()))
    assert countdowns == [5]


def test_repair_runs_every_five_minutes_and_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = celery_app.conf.beat_schedule["telephony-repair"]
    assert entry["task"] == "telephony.repair" and entry["schedule"] == 300.0
    assert celery_app.tasks["telephony.repair"].acks_late is True

    async def fake(settings: ApiSettings) -> dict[str, int]:
        return {"webhooks": 1, "recordings": 0, "orphan_calls": 0, "errors": 0}

    monkeypatch.setattr(telephony, "run_repair", fake)
    assert telephony.repair.run()["webhooks"] == 1
