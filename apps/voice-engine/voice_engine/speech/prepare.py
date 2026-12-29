"""Speech preparation: the step between the LLM's reply and the TTS.

    LLM text (as written)  ->  [validate -> clean -> normalize -> pronounce -> format]  ->  TTS

It runs as a Pipecat TTS *text transform* (`SpeechPreparer.tts_transform`), so it changes only
the text sent to Sarvam. The transcript, the browser test view and the LLM's own context keep
the reply exactly as the LLM wrote it: Pipecat's TTS service records the untransformed text in
its TTSTextFrames, and those are what the assistant aggregator stores.

Pipecat calls the transform once per sentence (sentence aggregation), so each call is small.
Everything is local string work: no LLM call, no network, typically well under a millisecond.
If anything here fails, the original text is spoken (a transform error would otherwise silence
the whole turn).
"""

from __future__ import annotations

import logging
import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from voice_engine.speech.normalize import (
    DANDA,
    Normalizer,
    Protected,
    script_language,
    strip_placeholders,
)
from voice_engine.speech.pronunciation import PronunciationDictionary

log = logging.getLogger(__name__)

# Longer than this, a text is spoken as it is (cleaned only): it is not a sentence, and the
# rules are not worth the time. Sarvam itself chunks long input.
MAX_INPUT_CHARS = 5000
_STATS_WINDOW = 2000

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\ufeff]")
_EMOJI = re.compile(
    r"[\U0001f000-\U0001faff\U0001fb00-\U0001fbff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u20e3]"
)
_MD_LINK = re.compile(r"\[([^\]\n]{1,200})\]\((?:[^)\s]{1,500})\)")
_MD_STRONG = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_MD_EMPHASIS = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_MD_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+", re.MULTILINE)
_MD_BULLET = re.compile(r"^\s*[-*•]\s+(?=\S)", re.MULTILINE)
# An unfilled "{{pending_amount}}" (with its rupee sign) is never read out: Sarvam says
# "pending underscore amount".
_TEMPLATE_FIELD = re.compile(r"(?:₹\s*)?\{\{[^{}\n]{0,80}\}\}")
_BRACKET_ASIDE = re.compile(r"\[[^\[\]\n]{0,80}\]")
_SPACES = re.compile(r"[ \t\u00a0\u2009\u202f]+")
_SPACE_BEFORE_PUNCT = re.compile(r" +([,.!?;:।])")
_REPEATED_PUNCT = re.compile(r"([!?।])\1+|\.{4,}")
_TERMINAL = tuple(".?!।॥…:;,")
_SPLIT_POINT = re.compile(r"[,;] ")
_MIN_PART = 25


@dataclass(frozen=True)
class SpeechConfig:
    normalization: bool = True
    # Hindi/Telugu speech says numbers in English words ("five thousand రూపాయలు").
    english_numbers: bool = True
    pronunciation: bool = True
    max_sentence_chars: int = 220


@dataclass(frozen=True)
class PreparedSpeech:
    original: str
    text: str
    language: str
    transformations: int
    duration_ms: float


@dataclass
class SpeechStats:
    """Per call: how long preparation took (p50/p95) and how much it changed."""

    durations_ms: deque[float] = field(default_factory=lambda: deque(maxlen=_STATS_WINDOW))
    pieces: int = 0
    changed: int = 0
    transformations: int = 0
    failures: int = 0

    def add(self, prepared: PreparedSpeech) -> None:
        self.durations_ms.append(prepared.duration_ms)
        self.pieces += 1
        self.transformations += prepared.transformations
        if prepared.text != prepared.original:
            self.changed += 1

    def percentile(self, p: float) -> float | None:
        if not self.durations_ms:
            return None
        ordered = sorted(self.durations_ms)
        index = min(len(ordered) - 1, max(0, round(p / 100 * len(ordered) + 0.5) - 1))
        return round(ordered[index], 3)

    def summary(self) -> dict[str, Any]:
        return {
            "speech_pieces": self.pieces,
            "speech_changed": self.changed,
            "speech_transformations": self.transformations,
            "speech_failures": self.failures,
            "speech_prep_p50_ms": self.percentile(50),
            "speech_prep_p95_ms": self.percentile(95),
        }


def clean_for_speech(text: str) -> tuple[str, int]:
    """TTS-safe text: no markdown, emoji, control characters, bracketed asides or stray
    whitespace. Returns (text, number of kinds of change made)."""
    changes = 0

    def apply(pattern: re.Pattern[str], repl: Any, value: str) -> str:
        nonlocal changes
        out = pattern.sub(repl, value)
        changes += out != value
        return out

    # Pipecat sends sentences with their surrounding spaces; keep one leading/trailing space
    # if there was one, so words of neighbouring pieces don't run together.
    lead = " " if text[:1].isspace() else ""
    trail = " " if text[-1:].isspace() else ""

    text = apply(_CONTROL, "", text)
    text = apply(_TEMPLATE_FIELD, "", text)
    text = apply(_EMOJI, "", text)
    text = apply(_MD_LINK, r"\1", text)
    text = apply(_MD_STRONG, r"\2", text)
    text = apply(_MD_EMPHASIS, r"\1", text)
    text = apply(_MD_HEADING, "", text)
    text = apply(_MD_BULLET, "", text)
    text = apply(_BRACKET_ASIDE, "", text)
    if "`" in text:
        text, changes = text.replace("`", ""), changes + 1
    # Separate lines are separate thoughts: give each one an end, then join them.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        changes += 1
    joined = " ".join(
        line if i == len(lines) - 1 or line.endswith(_TERMINAL) else line + "."
        for i, line in enumerate(lines)
    )
    core = _SPACES.sub(" ", joined)
    core = _SPACE_BEFORE_PUNCT.sub(r"\1", core)
    core = _REPEATED_PUNCT.sub(lambda m: "..." if m.group(0)[0] == "." else m.group(1), core)
    core = core.strip()
    changes += core != joined.strip()
    return (lead + core + trail if core else ""), changes


def split_long_sentences(text: str, max_chars: int, language: str) -> tuple[str, int]:
    """A sentence longer than `max_chars` is split at its own comma or semicolon nearest the
    middle (never inside a number like 5,000, never adding words). Shorter text is unchanged."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text, 0
    middle = len(text) // 2
    candidates = [
        m.start()
        for m in _SPLIT_POINT.finditer(text)
        if _MIN_PART <= m.start() <= len(text) - _MIN_PART
    ]
    if not candidates:
        return text, 0
    at = min(candidates, key=lambda i: abs(i - middle))
    end = "।" if language in DANDA else "."
    left, n1 = split_long_sentences(text[:at].rstrip() + end, max_chars, language)
    right, n2 = split_long_sentences(text[at + 1 :].lstrip(), max_chars, language)
    return f"{left} {right}", 1 + n1 + n2


class SpeechPreparer:
    """One per call. `language` follows the voice (the session updates it when a multilingual
    agent's voice switches); the script of each piece decides its rules."""

    def __init__(
        self,
        config: SpeechConfig,
        dictionary: PronunciationDictionary | None,
        language: str = "en-IN",
    ) -> None:
        self.config = config
        self.dictionary = dictionary if config.pronunciation else None
        self.language = language
        self.stats = SpeechStats()

    def prepare(self, text: Any, language: str | None = None) -> PreparedSpeech:
        started = time.perf_counter()
        if not isinstance(text, str):
            return PreparedSpeech("", "", language or self.language, 0, 0.0)
        cleaned, count = clean_for_speech(text)
        lang = script_language(cleaned, language or self.language)
        if cleaned.strip() and len(cleaned) <= MAX_INPUT_CHARS:
            protected = Protected()
            body = protected.protect_links(cleaned)
            if self.config.normalization:
                normalizer = Normalizer(
                    lang, protected, english_numbers=self.config.english_numbers
                )
                body = normalizer.run(body)
                count += normalizer.count
            if self.dictionary is not None:
                body, n = self.dictionary.apply(body, lang)
                count += n
            body, n = split_long_sentences(body, self.config.max_sentence_chars, lang)
            count += n
            cleaned = strip_placeholders(protected.restore(body))
        elapsed = (time.perf_counter() - started) * 1000
        return PreparedSpeech(text, cleaned, lang, count, elapsed)

    async def tts_transform(self, text: str, text_type: Any) -> str:
        """Pipecat `text_transforms` entry: the text the TTS will speak for `text`."""
        try:
            prepared = self.prepare(text)
        except Exception:
            self.stats.failures += 1
            log.warning("speech preparation failed; speaking the text as written", exc_info=True)
            return text
        self.stats.add(prepared)
        # Lengths and counts only: never the text itself (it can hold personal details).
        log.debug(
            "speech prepared",
            extra={
                "text_type": str(text_type),
                "original_chars": len(prepared.original),
                "prepared_chars": len(prepared.text),
                "language": prepared.language,
                "transformations": prepared.transformations,
                "prep_ms": round(prepared.duration_ms, 3),
            },
        )
        return prepared.text
