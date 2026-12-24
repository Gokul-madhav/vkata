"""Enqueue background tasks. The api never imports the worker package: it sends tasks by name
through the same Redis broker and stamps the request ID into the message headers (the worker's
`request_ids` module reads it back into its logs)."""

from __future__ import annotations

import logging
from typing import Protocol

from celery import Celery

from app.core.settings import ApiSettings
from shared_schemas.logging import get_request_id

log = logging.getLogger(__name__)

PROCESS_DOCUMENT = "knowledge.process_document"
# Jobs that may take minutes wait in their own line, so dialling and hang-ups never wait for
# them. Production has one worker program per line; a worker started without `-Q` does both.
DEFAULT_QUEUE, SLOW_QUEUE = "default", "slow"
SLOW_TASKS = (
    PROCESS_DOCUMENT,
    "contacts.import_file",
    "contacts.clean_files",
    "analysis.analyse_call",
    "deliveries.deliver",
    "telephony.fetch_recording",
    "telephony.purge_recordings",
    "telephony.retention",
    "usage.aggregate",
)
TASK_ROUTES = {name: {"queue": SLOW_QUEUE} for name in SLOW_TASKS}


class TaskQueue(Protocol):
    def enqueue(self, name: str, *args: str) -> None: ...


class CeleryTaskQueue:
    def __init__(self, broker_url: str) -> None:
        self._app = Celery("vkata-api", broker=broker_url)
        self._app.conf.update(
            task_serializer="json",
            accept_content=["json"],
            broker_connection_retry_on_startup=False,
            broker_connection_timeout=3,
            task_default_queue=DEFAULT_QUEUE,
            task_routes=TASK_ROUTES,
        )

    def enqueue(self, name: str, *args: str) -> None:
        self._app.send_task(
            name, args=list(args), headers={"request_id": get_request_id()}, retry=False
        )
        log.info("task enqueued", extra={"task": name})


class RecordingTaskQueue:
    """Tests: remembers what would have been sent."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, tuple[str, ...]]] = []

    def enqueue(self, name: str, *args: str) -> None:
        self.sent.append((name, args))


def try_enqueue(tasks: TaskQueue, name: str, *args: str) -> bool:
    """For work that a scheduled task also finds in the database: the request is already saved,
    so an unreachable queue only delays it."""
    try:
        tasks.enqueue(name, *args)
    except Exception as e:  # kombu, redis or socket errors
        log.warning("task not enqueued", extra={"task": name, "reason": type(e).__name__})
        return False
    return True


def create_task_queue(settings: ApiSettings) -> TaskQueue:
    return CeleryTaskQueue(settings.redis_url)
