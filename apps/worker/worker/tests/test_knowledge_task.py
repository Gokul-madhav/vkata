from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from app.core.settings import ApiSettings
from worker.celery_app import celery_app
from worker.tasks import knowledge


def test_task_is_registered_with_late_acks() -> None:
    task = celery_app.tasks["knowledge.process_document"]
    assert task.acks_late is True
    assert task.soft_time_limit == 600


def test_task_runs_the_api_processing_code(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def fake_process(*args: Any, **kwargs: Any) -> str:
        seen.update(kwargs)
        return "ready"

    monkeypatch.setattr(knowledge, "process", fake_process)
    monkeypatch.setattr(knowledge, "ApiSettings", lambda: ApiSettings(embedding_provider="fake"))
    org, doc = "7d4c1a5e-0000-4000-8000-000000000001", "7d4c1a5e-0000-4000-8000-000000000002"
    assert knowledge.process_document.run(org, doc) == "ready"
    assert str(seen["organization_id"]) == org and str(seen["document_id"]) == doc


def test_worker_process_resolves_every_foreign_key() -> None:
    """A fresh worker process must know every table (regression: NoReferencedTableError on the
    first live run, invisible in-process because the api tests import all models)."""
    code = (
        "import worker.celery_app, worker.tasks.knowledge;"
        "from app.database.base import Base;"
        "print(len(Base.metadata.sorted_tables))"
    )
    result = subprocess.run(  # noqa: S603  (fixed code, our own interpreter)
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
