"""Speak every reply in the voice of the language it is written in.

An agent may speak up to three languages, but a TTS service is built with one language and one
voice. Without this, a Hindi or Telugu reply on an English-first agent is read by the English
voice in English mode: understandable, but clumsy and robotic. This processor sits between the
LLM and the TTS, reads the script of each reply (Devanagari = Hindi, Telugu script = Telugu,
Latin = English) and switches the TTS language and voice before the reply is spoken.

LLM text streams in token by token, so the first tokens of a reply are held back until the
language is clear (a few tokens, well inside the time the TTS waits for a full sentence anyway).
Fixed lines (`TTSSpeakFrame`: disclosures, greeting, reprompts) are switched on their own text.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from pipecat.frames.frames import (
    Frame,
    InterruptionFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    SystemFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

log = logging.getLogger(__name__)

# Latin letters needed before an English reply is called English (a Hindi reply may start
# with "OK," before its first Devanagari word).
LATIN_DECIDE = 20
SENTENCE_END = frozenset(".?!।")
# Latin letters before a reply in a Hindi/Telugu conversation counts as an English sentence.
ENGLISH_SENTENCE = 40


def detect_language(  # noqa: PLR0911 - one return per rule reads best
    text: str, languages: tuple[str, ...], *, final: bool, current: str = "en-IN"
) -> str | None:
    """The agent language `text` is written in, or None while it can't tell yet.

    Hindi and Telugu replies mix in English words in English letters ("Okay, super!"), so in a
    Hindi or Telugu conversation a reply in English letters only moves to the English voice
    when it is a real English sentence; short bits stay in the current voice.
    """
    devanagari = telugu = latin = 0
    for ch in text:
        code = ord(ch)
        if 0x0900 <= code <= 0x097F:
            devanagari += 1
        elif 0x0C00 <= code <= 0x0C7F:
            telugu += 1
        elif ch.isascii() and ch.isalpha():
            latin += 1
    if telugu and "te-IN" in languages and telugu >= devanagari:
        return "te-IN"
    if devanagari and "hi-IN" in languages:
        return "hi-IN"
    if telugu and "te-IN" in languages:
        return "te-IN"
    if not latin:
        return None
    if current != "en-IN":
        if latin >= ENGLISH_SENTENCE and "en-IN" in languages:
            return "en-IN"
        return current if final else None
    sentence_done = any(ch in SENTENCE_END for ch in text)
    if latin and (final or sentence_done or latin >= LATIN_DECIDE) and "en-IN" in languages:
        return "en-IN"
    return None


class VoiceLanguageSwitcher(FrameProcessor):
    def __init__(
        self,
        *,
        languages: tuple[str, ...],
        initial: str,
        make_update: Callable[[str], Any],
        on_change: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._languages = languages
        self.current = initial
        self._make_update = make_update  # language -> TTS settings delta
        self._on_change = on_change
        self._deciding = False
        self._held: list[Frame] = []
        self._text = ""

    async def _switch(self, language: str | None) -> None:
        if language is None or language == self.current:
            return
        log.info("tts voice switched", extra={"from_language": self.current, "language": language})
        self.current = language
        await self.push_frame(TTSUpdateSettingsFrame(delta=self._make_update(language)))
        if self._on_change:
            self._on_change(language)

    async def _release(self, *, final: bool) -> None:
        if not self._deciding:
            return
        self._deciding = False
        await self._switch(
            detect_language(self._text, self._languages, final=final, current=self.current)
        )
        held, self._held = self._held, []
        for frame in held:
            await self.push_frame(frame)

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction is not FrameDirection.DOWNSTREAM:
            await self.push_frame(frame, direction)
            return
        if isinstance(frame, InterruptionFrame):
            self._deciding, self._held, self._text = False, [], ""
        elif isinstance(frame, LLMFullResponseStartFrame):
            await self._release(final=True)
            self._deciding, self._text = True, ""
        elif isinstance(frame, LLMTextFrame) and self._deciding:
            self._held.append(frame)
            self._text += frame.text
            if (
                detect_language(self._text, self._languages, final=False, current=self.current)
                is not None
            ):
                await self._release(final=False)
            return
        elif isinstance(frame, TTSSpeakFrame):
            await self._release(final=True)
            await self._switch(
                detect_language(frame.text, self._languages, final=True, current=self.current)
            )
        elif self._deciding and not isinstance(frame, SystemFrame):
            # End of the reply (or a tool call) before the language was clear.
            await self._release(final=True)
        await self.push_frame(frame, direction)
