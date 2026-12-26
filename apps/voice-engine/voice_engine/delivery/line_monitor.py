"""Line monitor: notices when the call's audio freezes, and whether we or the network caused it.

Plivo sends the caller's audio all the time, also when they are silent. So a gap in it means the
connection stalled (internet, tunnel, phone network) or this program was too busy to read it. The
second case shows as a late timer (`program_stall_max_ms`). Times only: no audio, no text.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from pipecat.frames.frames import Frame, InputAudioRawFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

log = logging.getLogger(__name__)
TICK_S = 0.25


class LineMonitor(FrameProcessor):
    def __init__(
        self,
        *,
        freeze_s: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.freeze_s = freeze_s
        self._clock = clock
        self._last: float | None = None
        self.freezes = 0
        self.longest_s = 0.0
        self.program_stall_s = 0.0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            self.heard()
        await self.push_frame(frame, direction)

    def heard(self) -> None:
        """Audio arrived from the caller's side."""
        now = self._clock()
        gap = now - self._last if self._last is not None else 0.0
        self._last = now
        self.longest_s = max(self.longest_s, gap)
        if gap >= self.freeze_s:
            self.freezes += 1
            log.warning("line froze: no audio from the caller", extra={"gap_ms": round(gap * 1000)})

    async def watch_program(self) -> None:
        """Runs for the whole call: how late a short timer fires is how long we were stuck."""
        while True:
            started = self._clock()
            await asyncio.sleep(TICK_S)
            self.program_stall_s = max(self.program_stall_s, self._clock() - started - TICK_S)

    def summary(self) -> dict[str, int]:
        return {
            "line_freezes": self.freezes,
            "line_gap_max_ms": round(self.longest_s * 1000),
            "program_stall_max_ms": round(self.program_stall_s * 1000),
        }
