"""Carry the request ID from whoever enqueues a task into the task's logs.

Publisher side: `before_task_publish` stamps the current request ID (or a new one) into the
message headers. Worker side: `task_prerun` puts it into the logging context and
`task_postrun` clears it, so every log line of a task carries the originating request ID.
"""

from __future__ import annotations

from typing import Any

from celery import Task
from celery.signals import before_task_publish, task_postrun, task_prerun

from shared_schemas.logging import get_request_id, new_request_id, reset_request_id, set_request_id

HEADER = "request_id"
_tokens: dict[str, Any] = {}


@before_task_publish.connect
def _stamp_request_id(headers: dict[str, Any] | None = None, **_: Any) -> None:
    if headers is not None and not headers.get(HEADER):
        headers[HEADER] = get_request_id() or new_request_id()


@task_prerun.connect
def _enter(task_id: str | None = None, task: Task[Any, Any] | None = None, **_: Any) -> None:
    rid = getattr(task.request, HEADER, None) if task is not None else None
    if task_id:
        _tokens[task_id] = set_request_id(rid or new_request_id())


@task_postrun.connect
def _exit(task_id: str | None = None, **_: Any) -> None:
    token = _tokens.pop(task_id, None) if task_id else None
    if token is not None:
        reset_request_id(token)
