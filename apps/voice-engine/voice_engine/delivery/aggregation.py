"""LLM text -> pieces for the voice (the "text aggregation" step).

Pipecat's own sentence aggregator (SimpleTextAggregator) cuts the streamed LLM text at sentence
ends. This subclass keeps that exactly and adds three things:

- a size cap: a piece never grows past `max_chars` (cut at a word boundary, never inside a word);
- "phrase" mode: also cut after `, ; :` (or a dash) once the piece is `min_chars` long, so a
  long first sentence starts speaking before its full stop arrives;
- "phrase" mode: text waiting longer than `max_wait_ms` (and at least `min_chars`) is sent at
  the next word boundary, so a slow LLM stream never leaves the caller in silence.
- "first_phrase" mode (the default): "phrase" for the first piece of each reply only, so the
  caller hears the agent sooner; the rest goes in whole sentences.

"sentence" mode never cuts mid-sentence by time: Sarvam synthesises each buffer
on its own, and half a sentence spoken alone sounds unnatural. Cuts only happen once a whole
word has arrived (the next character is a space), so words and numbers are never split, and never
right after a number: "3" must reach the voice together with "గంటలకు" to be said correctly.
Punctuation stays with its piece; the rest of the reply is flushed by Pipecat at turn end.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from typing import Literal

from pipecat.utils.text.base_text_aggregator import Aggregation, TextType
from pipecat.utils.text.simple_text_aggregator import SimpleTextAggregator, _LookaheadState

from voice_engine.speech.numbers_native import awaits_counted_word

Mode = Literal["sentence", "phrase", "first_phrase"]
CLAUSE_END = frozenset(",;:" + chr(0x2014) + chr(0x2013))  # comma ; : em dash, en dash


class DeliveryTextAggregator(SimpleTextAggregator):
    def __init__(
        self,
        *,
        mode: Mode = "sentence",
        min_chars: int = 30,
        max_chars: int = 150,
        max_wait_ms: int = 0,
        language: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        on_piece: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(aggregation_type=TextType.SENTENCE, language=language)  # type: ignore[no-untyped-call]
        self.mode = mode
        self.min_chars = min_chars
        self.max_chars = max(max_chars, min_chars)
        self.max_wait_s = max_wait_ms / 1000
        self._clock = clock
        self._on_piece = on_piece  # timing hook, told when a piece is cut
        self._started_at: float | None = None  # when the oldest buffered character arrived
        self._first = True  # nothing of this reply was sent yet

    async def aggregate(self, text: str) -> AsyncIterator[Aggregation]:
        for char in text:
            if not self._text.strip():
                self._started_at = self._clock()
            self._text += char
            sentence = await self._check_sentence_with_lookahead(char)
            if sentence is not None:
                self._started_at = self._clock() if self._text.strip() else None
                if sentence.text:
                    self._piece_ready()
                    yield sentence
                continue
            piece = self._phrase_cut(char)
            if piece:
                self._piece_ready()
                yield Aggregation(text=piece, type=TextType.SENTENCE)

    async def flush(self) -> Aggregation | None:
        rest = await super().flush()
        self._started_at = None
        if rest is not None and rest.text:
            self._piece_ready()
        self._first = True  # the reply is over
        return rest

    def _piece_ready(self) -> None:
        self._first = False
        if self._on_piece is not None:
            self._on_piece()

    def _phrase_cut(self, char: str) -> str | None:
        """The buffered text as one piece, when it should go now (None = keep buffering)."""
        # Only at a word boundary, and never while a possible sentence end is still being
        # checked (Pipecat's lookahead decides that one).
        if not char.isspace() or self._lookahead_state is not _LookaheadState.IDLE:
            return None
        body = self._text.strip()
        size = len(body)
        cut = size >= self.max_chars
        phrases = self.mode == "phrase" or (self.mode == "first_phrase" and self._first)
        if not cut and phrases and size >= self.min_chars:
            clause = body[-1] in CLAUSE_END
            waited = (
                self.max_wait_s > 0
                and self._started_at is not None
                and self._clock() - self._started_at >= self.max_wait_s
            )
            cut = clause or waited
        if not cut or awaits_counted_word(body):
            return None
        self._text = ""
        self._started_at = None
        return body.strip(" ")

    async def handle_interruption(self) -> None:
        await super().handle_interruption()  # type: ignore[no-untyped-call]
        self._started_at = None
        self._first = True

    async def reset(self) -> None:
        await super().reset()  # type: ignore[no-untyped-call]
        self._started_at = None
        self._first = True
