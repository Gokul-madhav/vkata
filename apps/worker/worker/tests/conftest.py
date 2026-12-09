"""Runs a real in-process Celery worker against the test Redis (no eager mode), so the
broker, headers and result backend are exercised exactly as in production."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from celery import Celery
from celery.contrib.testing.worker import start_worker

from worker.celery_app import celery_app


@pytest.fixture(scope="session")
def live_app() -> Iterator[Celery]:
    celery_app.conf.update(
        broker_url=os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/14"),
        result_backend=os.environ.get("TEST_RESULT_BACKEND", "redis://localhost:6379/13"),
    )
    with start_worker(celery_app, pool="solo", perform_ping_check=False, loglevel="WARNING"):
        yield celery_app
