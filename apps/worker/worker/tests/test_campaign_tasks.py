"""Phase 4 worker wiring: beat ticks the dispatcher, the tasks are registered with late acks,
the provider is FakeProvider only, and accepted fake dials schedule their scripted events."""

from __future__ import annotations

import subprocess
import sys
import uuid
from typing import Any

import pytest
from pydantic import SecretStr

from app.common.tasks import SLOW_TASKS, CeleryTaskQueue
from app.core.settings import ApiSettings
from app.modules.telephony.base import DialRequest
from app.modules.telephony.factory import AllowlistedProvider
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.plivo.provider import PlivoProvider
from worker.celery_app import celery_app
from worker.schedulers.beat import beat_schedule
from worker.tasks import campaigns, contacts

celery_app.loader.import_default_modules()  # as a worker does when it starts


def test_beat_runs_reconciliation_every_minute() -> None:
    entry = beat_schedule(300, 2.0, 60.0)["telephony-reconcile"]
    assert entry["task"] == "telephony.reconcile" and entry["schedule"] == 60.0
    assert celery_app.conf.beat_schedule["telephony-reconcile"]["task"] in celery_app.tasks


def test_fake_event_accepts_the_api_string_step(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []

    async def fake_run(_settings: object, _org: str, _call: str, step: int) -> bool:
        seen.append(step)
        return False

    monkeypatch.setattr(campaigns, "run_fake_event", fake_run)
    campaigns.fake_event.run(str(uuid.uuid4()), str(uuid.uuid4()), "0")
    assert seen == [0]


def test_beat_ticks_the_dispatcher() -> None:
    schedule = beat_schedule(300, 2.0)
    entry = schedule["campaign-dispatch"]
    assert entry["task"] == "campaigns.dispatch" and entry["schedule"] == 2.0
    assert entry["options"]["expires"] == 2.0  # stale ticks are dropped, not piled up
    assert celery_app.conf.beat_schedule["campaign-dispatch"]["task"] in celery_app.tasks


@pytest.mark.parametrize(
    "name",
    [
        "campaigns.dispatch",
        "telephony.fake_event",
        "contacts.import_file",
        "telephony.process_webhook",
        "telephony.start_recording",
        "telephony.fetch_recording",
        "telephony.purge_recordings",
        "telephony.reconcile",
    ],
)
def test_tasks_are_registered_with_late_acks(name: str) -> None:
    assert celery_app.tasks[name].acks_late is True


def test_alarms_are_checked_every_five_minutes() -> None:
    """It reads every business one by one: not every minute, and never into the next look."""
    entry = celery_app.conf.beat_schedule["alarms-check"]
    assert entry["schedule"] == entry["options"]["expires"] == 300.0
    assert 0 < (celery_app.tasks["alarms.check"].time_limit or 0) < 300


def test_long_jobs_wait_in_their_own_line() -> None:
    """Production has a worker for each queue; api and worker must agree on who does what."""
    for name, task in celery_app.tasks.items():
        if name.startswith("celery."):
            continue
        queue = celery_app.amqp.router.route({}, name)["queue"].name
        long = (task.time_limit or 0) >= 90 and name not in (
            "campaigns.dispatch",
            "telephony.repair",
        )
        assert queue == ("slow" if long else "default"), name
    api = CeleryTaskQueue("redis://unused")._app
    for name in SLOW_TASKS:
        assert name in celery_app.tasks
        assert api.amqp.router.route({}, name)["queue"].name == "slow"
    assert {q.name for q in celery_app.conf.task_queues} == {"default", "slow"}


def test_provider_follows_telephony_provider() -> None:
    assert isinstance(campaigns.provider_for(ApiSettings()), FakeProvider)
    plivo = ApiSettings().model_copy(
        update={
            "telephony_provider": "plivo",
            "plivo_auth_id": "MA",
            "plivo_auth_token": SecretStr("t"),
            "public_api_url": "https://api.example.test",
        }
    )
    provider = campaigns.provider_for(plivo)
    # Outside staging/production a real provider is always wrapped by the dial allow-list.
    assert isinstance(provider, AllowlistedProvider)
    assert isinstance(provider.inner, PlivoProvider)
    with pytest.raises(RuntimeError, match="PLIVO_AUTH_ID"):
        campaigns.provider_for(ApiSettings().model_copy(update={"telephony_provider": "plivo"}))


def test_accepted_fake_dial_schedules_the_first_event(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, Any, Any]] = []
    monkeypatch.setattr(
        celery_app,
        "send_task",
        lambda name, args, countdown: sent.append((name, args, countdown)),
    )
    req = DialRequest(
        call_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        to_e164="+919800000010",
        from_e164="+911601000000",
        idempotency_key="call:x:1",
    )
    campaigns.schedule_fake_events(ApiSettings(), req)
    assert sent == [("telephony.fake_event", [str(req.organization_id), str(req.call_id), 0], 2.0)]


def test_import_task_runs_the_api_import_code(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def fake_import(*args: Any, **kwargs: Any) -> str:
        seen.update(kwargs)
        return "completed"

    monkeypatch.setattr(contacts, "run_import", fake_import)
    org, imp = str(uuid.uuid4()), str(uuid.uuid4())
    assert contacts.import_file.run(org, imp) == "completed"
    assert str(seen["organization_id"]) == org and str(seen["import_id"]) == imp


def test_worker_process_with_phase_4_tasks_resolves_every_foreign_key() -> None:
    code = (
        "import worker.celery_app, worker.tasks.campaigns, worker.tasks.contacts,"
        " worker.tasks.telephony;"
        "from app.database.base import Base;"
        "print(len(Base.metadata.sorted_tables))"
    )
    result = subprocess.run(  # noqa: S603  (fixed code, our own interpreter)
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
