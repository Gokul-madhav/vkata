"""worker.ping: a real round-trip task (enqueue -> broker -> worker -> result backend)."""

from __future__ import annotations

import logging
import socket
from datetime import UTC, datetime

from shared_schemas.logging import get_request_id
from worker.celery_app import WORKER_VERSION, celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="worker.ping")
def ping(source: str = "manual") -> dict[str, str | None]:
    result = {
        "pong": "ok",
        "source": source,
        "worker": socket.gethostname(),
        "version": WORKER_VERSION,
        "request_id": get_request_id(),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    log.info("ping", extra={"source": source})
    return result
