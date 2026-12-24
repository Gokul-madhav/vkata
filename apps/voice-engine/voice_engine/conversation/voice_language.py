"""Speak every reply in the voice of the language it is written in.

An agent may speak several languages, but a TTS service is built with one language and one
voice. Without this, a Hindi or Telugu reply on an English-first agent is read by the English
voice in English mode: understandable, but clumsy and robotic. This processor sits between the
LLM and the TTS, reads the script of each reply (Devanagari = Hindi, Telugu, Tamil, Kannada,
Malayalam, Bengali, Gujarati, Punjabi or Odia script = that language, Latin = English) and
switches the TTS language and voice before the reply is spoken.

LLM text streams in token by token, so the first tokens of a reply are held back until the
language is clear (a few tokens, well inside the time the TTS waits for a full sentence anyway).
Marathi is written in Devanagari like Hindi: for an agent that speaks both, a reply is in the one
the LLM was told to use, and a fixed line is told by its words.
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

from shared_schemas.reply_language import devanagari_language
from voice_engine.speech.normalize import HINDI, MARATHI, script_counts

log = logging.getLogger(__name__)

# Latin letters needed before an English reply is called English (a Hindi reply may start
# with "OK," before its first Devanagari word).
LATIN_DECIDE = 20
SENTENCE_END = frozenset(".?!।")
# Latin letters before a reply in a Hindi/Telugu conversation counts as an English sentence.
ENGLISH_SENTENCE = 40


def detect_language(
    text: str,
    languages: tuple[str, ...],
    *,
    final: bool,
    current: str = "en-IN",
    wanted: str | None = None,
) -> str | None:
    """The agent language `text` is written in, or None while it can't tell yet.

    Hindi and Telugu replies mix in English words in English letters ("Okay, super!"), so in a
    Hindi or Telugu conversation a reply in English letters only moves to the English voice
    when it is a real English sentence; short bits stay in the current voice.
    """
    counts, latin = script_counts(text)
    if counts[HINDI] and MARATHI in languages:
        told = wanted if wanted in {HINDI, MARATHI} else None
        counts[told or devanagari_language(text, languages, current)] = counts.pop(HINDI)
    # The agent language whose script has most letters (a script the agent doesn't speak is
    # ignored); ties go to the earlier script in SCRIPTS.
    spoken = [lang for lang in counts if counts[lang] and lang in languages]
    if spoken:
        return max(spoken, key=lambda lang: counts[lang])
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
        wanted: Callable[[], str] | None = None,
    ) -> None:
        super().__init__()
        self._languages = languages
        self.current = initial
        self._make_update = make_update  # language -> TTS settings delta
        self._on_change = on_change
        self._wanted = wanted  # the language the LLM was told to answer in (reply_guide.py)
        self._deciding = False
        self._held: list[Frame] = []
        self._text = ""

    def _detect(self, *, final: bool) -> str | None:
        # The language it was told to answer in decides what a few English words mean: a short
        # English reply, or only the start ("Great choice!") of a Telugu one.
        wanted = self._wanted() if self._wanted is not None else None
        current = wanted or self.current
        return detect_language(
            self._text, self._languages, final=final, current=current, wanted=wanted
        )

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
        await self._switch(self._detect(final=final))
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
            if self._detect(final=False) is not None:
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
