"""Fixed-window rate limits in Redis. Identifiers (IPs, emails) are hashed before they become
Redis keys, so no raw PII sits in Redis.

When Redis doesn't answer, this process counts by itself with half the budget: people can still
sign in or send a form, and nothing is ever unlimited."""

from __future__ import annotations

import hashlib
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import AppError

log = logging.getLogger(__name__)
_LOCAL_KEYS = 20_000  # the oldest are forgotten first
_local: OrderedDict[str, tuple[int, float]] = OrderedDict()  # key -> (hits, end of the window)


@dataclass(frozen=True)
class Limit:
    name: str
    max_hits: int
    window_s: int

    @classmethod
    def parse(cls, name: str, spec: str) -> Limit:
        """`"5/300"` = at most 5 hits per 300 seconds."""
        hits, window = spec.split("/", 1)
        return cls(name, int(hits), int(window))


def wait_text(seconds: int) -> str:
    """ "in 5 minutes": rounded up, so trying again then works."""
    if seconds <= 60:
        return "in a minute"
    if seconds <= 3600:
        return f"in {-(-seconds // 60)} minutes"
    hours = -(-seconds // 3600)
    return f"in {hours} hours"


def _key(limit: Limit, identifier: str) -> str:
    digest = hashlib.sha256(identifier.strip().lower().encode()).hexdigest()[:32]
    return f"rl:{limit.name}:{digest}"


def _hit_local(key: str, limit: Limit) -> tuple[int, int]:
    now = time.monotonic()
    hits, end = _local.get(key, (0, 0.0))
    if end <= now:
        hits, end = 0, now + limit.window_s
        _local.pop(key, None)
    _local[key] = (hits + 1, end)
    while len(_local) > _LOCAL_KEYS:
        _local.popitem(last=False)
    return hits + 1, int(end - now)


async def hit(redis: Redis, limit: Limit, identifier: str) -> None:
    """Count one attempt; raise 429 with Retry-After once the window's budget is spent."""
    key = _key(limit, identifier)
    allowed = limit.max_hits
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, limit.window_s, nx=True)
            pipe.ttl(key)
            count, _, ttl = await pipe.execute()
    except (RedisError, OSError) as e:
        log.warning("rate limit counted without Redis", extra={"reason": type(e).__name__})
        count, ttl = _hit_local(key, limit)
        allowed = max(1, limit.max_hits // 2)
    if int(count) > allowed:
        retry = max(int(ttl), 1)
        raise AppError(
            "rate_limited",
            f"Too many attempts. Try again {wait_text(retry)}.",
            429,
            {"retry_after_s": retry},
            headers={"Retry-After": str(retry)},
        )


async def reset(redis: Redis, limit: Limit, identifier: str) -> None:
    key = _key(limit, identifier)
    _local.pop(key, None)
    try:
        await redis.delete(key)
    except (RedisError, OSError) as e:
        log.warning("rate limit not reset", extra={"reason": type(e).__name__})
