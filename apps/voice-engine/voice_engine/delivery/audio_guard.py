"""Audio guard: the last step before the phone line (TTS -> AudioGuard -> transport output).

Pipecat already drops interrupted audio inside the TTS service and clears the transport's
queue on an interruption. This guard is a second, cheap line of defence, one per call (no
shared state, so no audio can cross between calls):

- stale audio: after an interruption, interruptible audio of a reply that was cut off is
  dropped, so an old answer never plays after the caller spoke. Uninterruptible speech
  (disclosures, the transfer line, goodbyes) is never dropped;
- invalid frames: empty audio and non-mono audio are dropped; a stray odd byte of 16-bit PCM is
  carried into the next frame of the same reply instead of shifting every later sample;
- a breath between sentences: Bulbul v4 flash joins sentences with only ~0.15 s between them,
  which sounds read out. It opens every piece of text with digital silence, so that marks the
  join and `sentence_pause_ms` of silence is added there, never inside a word;
- no silent start: Bulbul also opens every reply with 0.1-0.2 s of silence, which the caller
  hears as a slower answer. It is cut (`trim_start`), up to the first sound;
- a memory bound: one reply may hold at most `max_reply_s` seconds of audio; more is dropped
  and logged once (a normal reply is a few seconds).

Frames are passed on in the order they arrive; nothing here reorders or duplicates audio.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from typing import Any

from pipecat.frames.frames import Frame, InterruptionFrame, TTSAudioRawFrame, TTSStoppedFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

log = logging.getLogger(__name__)
BYTES_PER_SAMPLE = 2  # linear16, what Sarvam sends and the Plivo serializer expects
STALE_MEMORY = 64  # interrupted replies remembered (ids only)
PIECE_START_MS = 40  # a new piece of text opens with at least this much digital silence

QUIET = 60  # samples up to this level (of 32767) are silence at the start of a reply
KEEP_MS = 20  # silence kept before the first sound, so a soft first letter isn't clipped
MAX_TRIM_MS = 400  # never cut more than this from one reply


def sound_starts_at(audio: bytes) -> int | None:
    """Byte offset of the first sample louder than silence; None when all of it is silent."""
    samples = memoryview(audio).cast("h")
    return next((i * BYTES_PER_SAMPLE for i, s in enumerate(samples) if abs(s) > QUIET), None)


def starts_new_piece(audio: bytes, sample_rate: int) -> bool:
    """True when the audio opens with digital silence and then has sound."""
    size = sample_rate * PIECE_START_MS // 1000 * BYTES_PER_SAMPLE
    return len(audio) > size and not any(audio[:size]) and any(audio[size:])


@dataclass
class GuardStats:
    frames: int = 0
    audio_bytes: int = 0
    dropped_stale: int = 0
    dropped_invalid: int = 0
    dropped_over_limit: int = 0
    interruptions: int = 0
    pauses_added: int = 0
    trimmed_ms: int = 0

    def summary(self) -> dict[str, int]:
        return {
            "audio_frames": self.frames,
            "audio_dropped_stale": self.dropped_stale,
            "audio_dropped_invalid": self.dropped_invalid,
            "audio_dropped_over_limit": self.dropped_over_limit,
            "sentence_pauses_added": self.pauses_added,
            "start_silence_trimmed_ms": self.trimmed_ms,
        }


class AudioGuard(FrameProcessor):
    def __init__(
        self,
        *,
        max_reply_s: float = 60.0,
        sentence_pause_ms: int = 0,
        trim_start: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.max_reply_s = max_reply_s
        self.sentence_pause_ms = sentence_pause_ms
        self.trim_start = trim_start
        self.stats = GuardStats()
        self._cut: dict[Any, int] = {}  # reply -> ms of silence cut from its start
        self._sounding: set[Any] = set()  # replies whose first sound has passed
        self._open: dict[Any, int] = {}  # reply (context id) -> audio bytes passed so far
        self._carry: dict[Any, bytes] = {}  # reply -> a stray odd byte waiting for its pair
        self._stale: deque[Any] = deque(maxlen=STALE_MEMORY)
        self._warned: set[Any] = set()

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction is FrameDirection.DOWNSTREAM:
            if isinstance(frame, TTSAudioRawFrame):
                if not self._admit(frame):
                    return
            elif isinstance(frame, InterruptionFrame):
                self._interrupted()
            elif isinstance(frame, TTSStoppedFrame):
                self._closed(frame.context_id)
        await self.push_frame(frame, direction)

    def _interrupted(self) -> None:
        self.stats.interruptions += 1
        for context in self._open:
            self._stale.append(context)
        self._open.clear()
        self._carry.clear()
        self._cut.clear()
        self._sounding.clear()

    def _closed(self, context: Any) -> None:
        self._open.pop(context, None)
        self._carry.pop(context, None)
        self._cut.pop(context, None)
        self._sounding.discard(context)
        self._warned.discard(context)

    def _without_silent_start(self, context: Any, audio: bytes, sample_rate: int) -> bytes:
        """`audio` without the silence before the reply's first sound. A little always stays, so
        even a silent reply counts as spoken and the call never waits for it to start."""
        per_ms = sample_rate * BYTES_PER_SAMPLE // 1000
        done = self._cut.get(context, 0)
        sound = sound_starts_at(audio)
        if sound is not None:
            self._sounding.add(context)
        silent = max(0, (len(audio) if sound is None else sound) - KEEP_MS * per_ms)
        cut = min(silent, max(0, MAX_TRIM_MS - done) * per_ms)
        self._cut[context] = done + cut // per_ms
        self.stats.trimmed_ms += cut // per_ms
        return audio[cut:]

    def _admit(self, frame: TTSAudioRawFrame) -> bool:
        context = frame.context_id
        if frame.interruptible and context is not None and context in self._stale:
            self.stats.dropped_stale += 1
            return False
        audio = self._carry.pop(context, b"") + bytes(frame.audio or b"")
        if len(audio) % BYTES_PER_SAMPLE:
            self._carry[context] = audio[-1:]
            audio = audio[:-1]
        if not audio or frame.num_channels != 1 or frame.sample_rate <= 0:
            self.stats.dropped_invalid += 1
            return False
        if self.trim_start and context not in self._sounding:
            audio = self._without_silent_start(context, audio, frame.sample_rate)
        elif (
            self.sentence_pause_ms > 0
            and context in self._open  # not before the first words of a reply
            and starts_new_piece(audio, frame.sample_rate)
        ):
            samples = frame.sample_rate * self.sentence_pause_ms // 1000
            audio = bytes(samples * BYTES_PER_SAMPLE) + audio
            self.stats.pauses_added += 1
        used = self._open.get(context, 0) + len(audio)
        limit = self.max_reply_s * frame.sample_rate * BYTES_PER_SAMPLE
        if used > limit:
            self.stats.dropped_over_limit += 1
            if context not in self._warned:
                self._warned.add(context)
                log.warning(
                    "reply audio over the per-reply limit; dropping the rest",
                    extra={"limit_s": self.max_reply_s},
                )
            return False
        self._open[context] = used
        if len(audio) != len(frame.audio):
            frame.audio = audio
            frame.num_frames = len(audio) // BYTES_PER_SAMPLE  # derived once at creation
        self.stats.frames += 1
        self.stats.audio_bytes += len(audio)
        return True
