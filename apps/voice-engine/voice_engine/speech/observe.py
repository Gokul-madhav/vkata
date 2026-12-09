"""TTS generation start/completion, for logs and the end-of-call summary (no text logged)."""

from __future__ import annotations

import logging
import time
from typing import Any

from pipecat.frames.frames import TTSStartedFrame, TTSStoppedFrame
from pipecat.observers.base_observer import BaseObserver, FramePushed

log = logging.getLogger(__name__)


class TTSActivityObserver(BaseObserver):
    def __init__(self) -> None:
        super().__init__()
        self.generations = 0
        self._seen: set[int] = set()
        self._started: dict[Any, float] = {}

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        if not isinstance(frame, TTSStartedFrame | TTSStoppedFrame) or frame.id in self._seen:
            return
        self._seen.add(frame.id)
        context = getattr(frame, "context_id", None)
        if isinstance(frame, TTSStartedFrame):
            self.generations += 1
            self._started[context] = time.monotonic()
            log.debug("tts generation started", extra={"tts_context": str(context)})
            return
        began = self._started.pop(context, None)
        log.debug(
            "tts generation completed",
            extra={
                "tts_context": str(context),
                "tts_ms": round((time.monotonic() - began) * 1000) if began else None,
            },
        )
