"""Live-session registry: how many calls this task is handling, and whether it is draining.

Each live Pipecat session is registered here; on shutdown `drain` waits for them (Phase 6).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class CapacityError(Exception):
    """No new session: draining or at max capacity."""


class SessionRegistry:
    def __init__(self, max_sessions: int) -> None:
        self.max_sessions = max_sessions
        self.draining = False
        self._active: set[str] = set()
        self._lock = asyncio.Lock()

    @property
    def active(self) -> int:
        return len(self._active)

    @property
    def accepting(self) -> bool:
        return not self.draining and self.active < self.max_sessions

    def start_draining(self) -> None:
        self.draining = True

    @asynccontextmanager
    async def session(self, session_id: str) -> AsyncIterator[None]:
        async with self._lock:
            if self.draining:
                raise CapacityError("draining")
            if self.active >= self.max_sessions:
                raise CapacityError("at capacity")
            self._active.add(session_id)
        try:
            yield
        finally:
            async with self._lock:
                self._active.discard(session_id)


async def drain(
    registry: SessionRegistry,
    *,
    timeout_s: float,
    force_end: asyncio.Event,
    grace_s: float = 30.0,
    poll_s: float = 0.5,
) -> bool:
    """Stop taking sessions and wait for live ones to finish. After `timeout_s`, tell the
    survivors to say goodbye and end (`force_end`), then wait up to `grace_s` more.
    True if every session ended."""
    registry.start_draining()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while registry.active and loop.time() < deadline:  # noqa: ASYNC110  (bounded poll)
        await asyncio.sleep(poll_s)
    if registry.active:
        force_end.set()
        deadline = loop.time() + grace_s
        while registry.active and loop.time() < deadline:  # noqa: ASYNC110
            await asyncio.sleep(poll_s)
    return registry.active == 0
