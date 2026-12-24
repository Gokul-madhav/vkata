"""Conversation control, independent of Pipecat so it can be tested with plain timers
(voice-engine.md section 5):

- silence: no caller speech for the agent's `silence_timeout_s` -> re-prompt (up to
  `silence_reprompts` times) -> polite goodbye -> end (`silence`);
- max duration: `wrap_up_warning_s` before the limit the LLM is told to wrap up; at the limit a
  fixed goodbye -> end (`max_duration`);
- dead air: the caller finished but no agent audio after `dead_air_s` -> a holding phrase; a
  second time in a row -> apology -> end (`technical`). Never leave the line silent;
- one ending only: the first reason wins, later triggers are ignored.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from voice_engine.conversation.phrases import Phrases

log = logging.getLogger(__name__)


class ControlActions(Protocol):
    async def say(self, text: str) -> None: ...

    async def say_and_end(self, text: str, reason: str) -> None: ...

    async def nudge(self, note: str) -> None:
        """Add a note to the LLM context without speaking (wrap-up warning)."""
        ...


@dataclass(frozen=True)
class ControlLimits:
    silence_reprompts: int
    max_duration_s: float
    wrap_up_warning_s: float
    dead_air_s: float


WRAP_UP_NOTE = (
    "(System note, not from the caller: the call must end in about {s} seconds. Finish your "
    "current point, say a short goodbye and use end_call.)"
)


class CallControl:
    def __init__(self, phrases: Phrases, limits: ControlLimits, actions: ControlActions) -> None:
        self.phrases = phrases
        self.limits = limits
        self.actions = actions
        self.end_reason: str | None = None
        self.idle_count = 0
        self.dead_air_count = 0
        self._dead_air: asyncio.Task[None] | None = None
        self._holding = False
        self._reply_started = False
        # The call ends while the caller still waits for a reply: the LLM may hang.
        self.reply_missing = False
        self._timers: list[asyncio.Task[None]] = []

    @property
    def ending(self) -> bool:
        return self.end_reason is not None

    # ---- lifecycle ----

    def start(self) -> None:
        warn_at = self.limits.max_duration_s - self.limits.wrap_up_warning_s
        if warn_at > 0:
            self._timers.append(self._later(warn_at, self._wrap_up_warning))
        self._timers.append(self._later(self.limits.max_duration_s, self._max_duration))

    def stop(self) -> None:
        for task in [*self._timers, self._dead_air]:
            if task is not None and not task.done():
                task.cancel()
        self._timers.clear()
        self._dead_air = None

    def _later(self, delay: float, fn: Callable[[], Awaitable[None]]) -> asyncio.Task[None]:
        async def run() -> None:
            await asyncio.sleep(delay)
            await fn()

        return asyncio.create_task(run())

    # ---- endings ----

    async def end(self, reason: str, text: str | None) -> bool:
        """Say `text` (if any) and end. False if the call is already ending."""
        if self.ending:
            return False
        self.end_reason = reason
        self.reply_missing = self.reply_missing or self._dead_air is not None
        self._cancel_dead_air()
        log.info("ending call", extra={"reason": reason})
        await self.actions.say_and_end(text or "", reason)
        return True

    def mark_ending(self, reason: str) -> bool:
        """The LLM's end_call or a transfer: the pipeline ends itself after its goodbye."""
        if self.ending:
            return False
        self.end_reason = reason
        self._cancel_dead_air()
        return True

    async def _wrap_up_warning(self) -> None:
        if not self.ending:
            await self.actions.nudge(WRAP_UP_NOTE.format(s=int(self.limits.wrap_up_warning_s)))

    async def _max_duration(self) -> None:
        await self.end("max_duration", self.phrases.wrap_up)

    # ---- silence ----

    async def on_user_idle(self) -> None:
        if self.ending:
            return
        self.idle_count += 1
        if self.idle_count <= self.limits.silence_reprompts:
            await self.actions.say(self.phrases.reprompt)
        else:
            await self.end("silence", self.phrases.goodbye_silence)

    def on_user_started(self) -> None:
        self.idle_count = 0
        self._holding = False
        self._cancel_dead_air()

    # ---- dead air ----

    def on_user_stopped(self) -> None:
        if self.ending:
            return
        self._reply_started = False
        self._cancel_dead_air()
        self._dead_air = self._later(self.limits.dead_air_s, self._on_dead_air)

    def on_reply_text(self) -> None:
        """The LLM started writing its reply (after any tool calls): audio follows within a
        moment, so the dead-air clock restarts instead of a holding line talking over it."""
        if self._reply_started or self.ending or self._dead_air is None or self._holding:
            return
        self._reply_started = True
        self._cancel_dead_air()
        self._dead_air = self._later(self.limits.dead_air_s, self._on_dead_air)

    def on_bot_started(self) -> None:
        if self._holding:
            # Our own holding phrase is playing: keep waiting for the real reply.
            self._holding = False
            if not self.ending:
                self._cancel_dead_air()
                self._dead_air = self._later(self.limits.dead_air_s, self._on_dead_air)
            return
        self.dead_air_count = 0
        self._cancel_dead_air()

    def _cancel_dead_air(self) -> None:
        if self._dead_air is not None and not self._dead_air.done():
            self._dead_air.cancel()
        self._dead_air = None

    async def _on_dead_air(self) -> None:
        self._dead_air = None
        if self.ending:
            return
        self.dead_air_count += 1
        if self.dead_air_count == 1:
            log.warning("dead air: holding phrase")
            self._holding = True
            self._dead_air = self._later(self.limits.dead_air_s, self._on_dead_air)
            await self.actions.say(self.phrases.holding)
        else:
            log.warning("dead air again: ending")
            self.reply_missing = True
            await self.end("technical", self.phrases.technical_goodbye)

    async def on_fatal_error(self) -> None:
        await self.end("technical", self.phrases.technical_goodbye)
