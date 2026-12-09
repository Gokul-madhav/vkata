"""Fixed-window rate limits in Redis. Identifiers (IPs, emails) are hashed before they become
Redis keys, so no raw PII sits in Redis."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from redis.asyncio import Redis

from app.core.errors import AppError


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


def _key(limit: Limit, identifier: str) -> str:
    digest = hashlib.sha256(identifier.strip().lower().encode()).hexdigest()[:32]
    return f"rl:{limit.name}:{digest}"


async def hit(redis: Redis, limit: Limit, identifier: str) -> None:
    """Count one attempt; raise 429 with Retry-After once the window's budget is spent."""
    key = _key(limit, identifier)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, limit.window_s, nx=True)
        pipe.ttl(key)
        count, _, ttl = await pipe.execute()
    if int(count) > limit.max_hits:
        retry = max(int(ttl), 1)
        raise AppError(
            "rate_limited",
            "Too many attempts. Please wait and try again.",
            429,
            {"retry_after_s": retry},
            headers={"Retry-After": str(retry)},
        )


async def reset(redis: Redis, limit: Limit, identifier: str) -> None:
    await redis.delete(_key(limit, identifier))
