"""What a session reports: transcript segments, per-turn latency, usage.

Collected in memory and flushed in batches to a `ReportSink` (the api on a phone call; the
browser in a test). Nothing here logs transcript text (voice-engine.md section 8).
"""

from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from pipecat.frames.frames import InterruptionFrame, MetricsFrame
from pipecat.metrics.metrics import (
    LLMUsageMetricsData,
    STTUsageMetricsData,
    TTSUsageMetricsData,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.processors.frame_processor import FrameDirection

log = logging.getLogger(__name__)

# UserBotLatencyObserver contribution keys -> our columns (same mapping as the spike).
CONTRIBUTION_COLUMNS = {
    "endpointing_wait": "vad_stop_ms",
    "transcription": "stt_final_ms",
    "turn_detection": "turn_detect_ms",
    "llm_inference": "llm_first_token_ms",
    "awaiting_speakable_text": "llm_first_token_ms",
    "speech_synthesis": "tts_first_byte_ms",
}


@dataclass
class Segment:
    seq: int
    speaker: str
    text: str
    start_ms: int | None
    end_ms: int | None
    interrupted: bool = False
    language: str | None = None


@dataclass
class Turn:
    turn_no: int
    total_ms: int
    vad_stop_ms: int | None = None
    stt_final_ms: int | None = None
    turn_detect_ms: int | None = None
    llm_first_token_ms: int | None = None
    tts_first_byte_ms: int | None = None


@dataclass
class Usage:
    call_seconds: float = 0.0
    stt_audio_seconds: float = 0.0
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_cache_read_tokens: int = 0
    tts_characters: int = 0


class ReportSink(Protocol):
    async def segments(self, items: list[dict[str, Any]]) -> None: ...

    async def turns(self, items: list[dict[str, Any]]) -> None: ...


def _ms(seconds: float) -> int:
    return max(0, round(seconds * 1000))


def turn_from_breakdown(turn_no: int, breakdown: Any) -> Turn:
    turn = Turn(turn_no=turn_no, total_ms=_ms(float(breakdown.total_secs)))
    sums: dict[str, int] = {}
    for c in getattr(breakdown, "contributions", []) or []:
        column = CONTRIBUTION_COLUMNS.get(str(c.key))
        if column:
            sums[column] = sums.get(column, 0) + _ms(float(c.duration_secs))
    for column, value in sums.items():
        setattr(turn, column, value)
    return turn


@dataclass
class CallReport:
    """Everything a session learns, plus the parts not yet sent."""

    started: float = field(default_factory=time.monotonic)
    usage: Usage = field(default_factory=Usage)
    stt_usage_seen: bool = False
    _segments: list[Segment] = field(default_factory=list)
    _turns: list[Turn] = field(default_factory=list)
    _seq: int = 0
    _turn_no: int = 0
    _sent_segments: int = 0
    _sent_turns: int = 0

    def now_ms(self) -> int:
        return _ms(time.monotonic() - self.started)

    def add_segment(
        self,
        speaker: str,
        text: str,
        *,
        start_ms: int | None = None,
        interrupted: bool = False,
        language: str | None = None,
    ) -> Segment | None:
        text = (text or "").strip()
        if not text:
            return None
        seg = Segment(
            seq=self._seq,
            speaker=speaker,
            text=text[:4000],
            start_ms=start_ms,
            end_ms=self.now_ms(),
            interrupted=interrupted,
            language=language,
        )
        self._seq += 1
        self._segments.append(seg)
        return seg

    def add_turn(self, breakdown: Any, *, greeting: bool) -> Turn:
        if greeting:
            number = 0
        else:
            self._turn_no += 1
            number = self._turn_no
        turn = turn_from_breakdown(number, breakdown)
        self._turns.append(turn)
        return turn

    @property
    def segments(self) -> list[Segment]:
        return list(self._segments)

    @property
    def turns(self) -> list[Turn]:
        return list(self._turns)

    def finish(self) -> Usage:
        self.usage.call_seconds = round(time.monotonic() - self.started, 1)
        if not self.stt_usage_seen:
            # Streaming STT bills the audio it is sent: the whole stream.
            self.usage.stt_audio_seconds = self.usage.call_seconds
        return self.usage

    async def flush(self, sink: ReportSink) -> None:
        """Send what is new. A failed post keeps it for the next flush."""
        new_segments = self._segments[self._sent_segments :]
        if new_segments:
            await sink.segments([asdict(s) for s in new_segments])
            self._sent_segments += len(new_segments)
        new_turns = self._turns[self._sent_turns :]
        if new_turns:
            await sink.turns([asdict(t) for t in new_turns])
            self._sent_turns += len(new_turns)

    def p50_p95(self) -> tuple[int | None, int | None]:
        values = sorted(t.total_ms for t in self._turns if t.turn_no > 0)
        if not values:
            return None, None

        def pct(p: float) -> int:
            return values[min(len(values) - 1, round(p * (len(values) - 1)))]

        return pct(0.5), pct(0.95)


class TurnLatencyObserver(UserBotLatencyObserver):
    """Pipecat's reply-time observer, for turns that are confirmed by their transcript.

    With `barge_in_min_words` the caller's turn starts (and sends an interruption) only after
    they stopped speaking and were transcribed. The base class clears its marks on every
    interruption, so it lost when the caller stopped and most replies were never timed. Marks of
    the caller's own turn are kept; those of the reply that was cut off still go.
    """

    async def on_push_frame(self, data: FramePushed) -> None:
        if (
            not isinstance(data.frame, InterruptionFrame)
            or data.direction is not FrameDirection.DOWNSTREAM
            or self._user_stopped_time is None
        ):
            await super().on_push_frame(data)
            return
        kept = [m for m in self._moments if m.kind.name in ("VAD_STOP", "TRANSCRIPT")]
        started, turn = self._user_turn_start_time, self._user_turn
        await super().on_push_frame(data)
        self._moments, self._user_turn_start_time, self._user_turn = kept, started, turn


class UsageObserver(BaseObserver):
    """Adds up the usage metrics Pipecat services emit (tokens, characters, STT seconds)."""

    def __init__(self, report: CallReport) -> None:
        super().__init__()
        self._report = report
        self._seen: set[int] = set()

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        if not isinstance(frame, MetricsFrame) or frame.id in self._seen:
            return
        self._seen.add(frame.id)
        usage = self._report.usage
        for item in frame.data:
            if isinstance(item, LLMUsageMetricsData):
                usage.llm_input_tokens += int(item.value.prompt_tokens or 0)
                usage.llm_output_tokens += int(item.value.completion_tokens or 0)
                usage.llm_cache_read_tokens += int(item.value.cache_read_input_tokens or 0)
            elif isinstance(item, TTSUsageMetricsData):
                usage.tts_characters += int(item.value or 0)
            elif isinstance(item, STTUsageMetricsData):
                self._report.stt_usage_seen = True
                usage.stt_audio_seconds += float(item.value.audio_seconds or 0)
