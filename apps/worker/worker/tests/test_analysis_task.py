"""A crash in our own code during analysis is tried again, but not for ever."""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from typing import Any

import pytest

from app.core.settings import ApiSettings
from worker.tasks import analysis


class _Session:
    async def rollback(self) -> None: ...

    async def commit(self) -> None: ...


def test_a_crash_is_given_up_after_the_last_try(monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[str] = []

    @contextlib.asynccontextmanager
    async def session() -> Any:
        yield _Session()

    @contextlib.asynccontextmanager
    async def database(_settings: ApiSettings) -> Any:
        yield session

    async def crash(*_: Any) -> str:
        raise KeyError("a fault of our own")

    async def failed(_s: Any, _call: uuid.UUID, error: str) -> None:
        done.append(error)

    async def dequeue(_s: Any, _call: uuid.UUID) -> None:
        done.append("dequeued")

    async def tenant(*_: Any, **__: Any) -> None: ...

    monkeypatch.setattr(analysis, "database", database)
    monkeypatch.setattr(analysis, "analyse_call", crash)
    monkeypatch.setattr(analysis, "failed", failed)
    monkeypatch.setattr(analysis, "dequeue", dequeue)
    monkeypatch.setattr(analysis, "set_tenant", tenant)
    settings = ApiSettings()
    org, call, model = str(uuid.uuid4()), str(uuid.uuid4()), object()

    def run(attempt: int) -> str:
        return asyncio.run(
            analysis.run_analyse(settings, org, call, attempt, model)  # type: ignore[arg-type]
        )

    with pytest.raises(KeyError):
        run(1)
    assert done == []  # stays queued: the lease brings it back
    assert run(settings.analysis_max_attempts) == "failed"
    assert done[-1] == "dequeued" and "went wrong" in done[0]
