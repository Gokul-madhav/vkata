"""Stage-by-stage reply timing, per call, with p50/p95/p99 (logs only, nothing stored).

Each caller turn is measured from the moment the caller stopped talking (VAD) to:

- llm_first_token   first LLM text
- first_phrase      first piece cut by the aggregator (delivery/aggregation.py)
- tts_request       TTS asked for audio (TTSStartedFrame)
- tts_first_audio   first audio bytes back from Sarvam
- first_audio_sent  first audio frame handed to the phone transport (after the AudioGuard)
- first_audible     the transport started playing (BotStartedSpeakingFrame): the caller hears it
- response_complete the agent finished speaking

and for barge-in, from the caller starting to talk over the agent to:

- interrupt_detect  the interruption reached the pipeline (InterruptionFrame)
- interrupt_stop    the agent's audio stopped (BotStoppedSpeakingFrame)

Times use the pipeline clock carried by each frame push, so observer lag doesn't count. The
greeting (no caller turn before it) is not measured here; the existing per-turn latency in
reporting.py still covers it.
"""

from __future__ import annotations

import math
from typing import Any

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    LLMTextFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed

TURN_STAGES = (
    "llm_first_token",
    "first_phrase",
    "tts_request",
    "tts_first_audio",
    "first_audio_sent",
    "first_audible",
    "response_complete",
)
INTERRUPT_STAGES = ("interrupt_detect", "interrupt_stop")
MAX_SAMPLES = 2000  # per stage per call: bounded memory on very long calls


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (p in 0..100)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


class SpeechTimingObserver(BaseObserver):
    def __init__(self, *, audio_guard: Any = None) -> None:
        super().__init__()
        self._guard = audio_guard
        self.samples: dict[str, list[float]] = {s: [] for s in TURN_STAGES + INTERRUPT_STAGES}
        self._seen: set[int] = set()
        self._anchor: float | None = None  # caller stopped talking (seconds, pipeline clock)
        self._marked: set[str] = set()
        self._bot_speaking = False
        self._barge_at: float | None = None
        self._last_ts: float = 0.0

    # ---- hooks ----

    def phrase_ready(self) -> None:
        """Called by the aggregator when it cuts a piece (it has no frame of its own)."""
        self._mark("first_phrase", self._last_ts)

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        now = data.timestamp / 1e9
        self._last_ts = max(self._last_ts, now)
        if isinstance(frame, TTSAudioRawFrame):
            # Two moments for audio: leaving the TTS, then leaving the guard to the transport.
            if self._guard is not None and data.source is self._guard:
                self._mark("first_audio_sent", now)
            else:
                self._mark("tts_first_audio", now)
            return
        if frame.id in self._seen:
            return
        self._seen.add(frame.id)
        if len(self._seen) > 10_000:
            self._seen.clear()
        if isinstance(frame, LLMTextFrame):
            self._mark("llm_first_token", now)
        elif isinstance(frame, TTSStartedFrame):
            self._mark("tts_request", now)
        else:
            self._on_speaking(frame, now)

    def _on_speaking(self, frame: Any, now: float) -> None:
        """Caller and agent speech start/stop, and interruptions."""
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            self._anchor, self._marked = now, set()
        elif isinstance(frame, VADUserStartedSpeakingFrame):
            self._barge_at = now if self._bot_speaking else None
        elif isinstance(frame, InterruptionFrame):
            if self._barge_at is not None:
                self._add("interrupt_detect", now - self._barge_at)
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
            self._mark("first_audible", now)
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
            if self._barge_at is not None:
                self._add("interrupt_stop", now - self._barge_at)
                self._barge_at = None
            self._mark("response_complete", now)
            self._anchor = None  # this turn is done; the next caller stop opens a new one

    # ---- results ----

    def _mark(self, stage: str, now: float) -> None:
        if self._anchor is None or stage in self._marked:
            return
        self._marked.add(stage)
        self._add(stage, now - self._anchor)

    def _add(self, stage: str, seconds: float) -> None:
        values = self.samples[stage]
        if len(values) < MAX_SAMPLES and seconds >= 0:
            values.append(seconds * 1000)

    def summary(self) -> dict[str, int]:
        """`<stage>_p50_ms`, `_p95_ms`, `_p99_ms` for every stage that has samples."""
        out: dict[str, int] = {}
        for stage, values in self.samples.items():
            for p in (50, 95, 99):
                value = percentile(values, p)
                if value is not None:
                    out[f"{stage}_p{p}_ms"] = round(value)
        return out
