"""worker.ping: a real round-trip task (enqueue -> broker -> worker -> result backend).

Sent by beat every minute, it also leaves the time in Redis: the api's /health/all turns red when
that time gets old, so one check covers both beat and the worker."""

from __future__ import annotations

import logging
import socket
import time
from datetime import UTC, datetime

from redis import Redis

from shared_schemas.health import SLOW_HEARTBEAT_KEY, WORKER_HEARTBEAT_KEY
from shared_schemas.logging import get_request_id
from worker.celery_app import WORKER_VERSION, celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="worker.ping", ignore_result=False)
def ping(source: str = "manual") -> dict[str, str | None]:
    result = {
        "pong": "ok",
        "source": source,
        "worker": socket.gethostname(),
        "version": WORKER_VERSION,
        "request_id": get_request_id(),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    key = {"beat": WORKER_HEARTBEAT_KEY, "beat-slow": SLOW_HEARTBEAT_KEY}.get(source)
    if key:
        with Redis.from_url(celery_app.conf.broker_url, socket_timeout=5) as redis:
            redis.set(key, int(time.time()))
    log.info("ping", extra={"source": source})
    return result
