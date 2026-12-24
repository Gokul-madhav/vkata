"""Pronunciation dictionary: words the voice says wrong, and what to send instead.

The file format is Sarvam's own pronunciation-dictionary format, so the same JSON can be
uploaded to Sarvam later (POST /text-to-speech/pronunciation-dictionary, then `dict_id` in the
TTS config) without conversion:

    {"pronunciations": {"en-IN": {"GST": "G S T"}, "hi-IN": {...}, "te-IN": {...}}}

Here it is applied locally, before the text reaches the TTS, so it works with any TTS vendor,
costs no network call and is unit-testable. Layers merge in order (built-in, then the
deployment file in PRONUNCIATION_DICTIONARY_PATH, then, later, an organization's own), later
layers winning per word.

Matching: whole words only, case-sensitive (so "GST" matches but "gst" in a URL-like word does
not). A reply in Hindi or Telugu often carries English words in English letters, so the en-IN
block applies to every reply; the reply language's own block is applied first.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

LANGUAGES = (
    "en-IN",
    "hi-IN",
    "te-IN",
    "ta-IN",
    "kn-IN",
    "ml-IN",
    "bn-IN",
    "mr-IN",
    "gu-IN",
    "pa-IN",
    "od-IN",
)
MAX_ENTRIES_PER_LANGUAGE = 1000  # Sarvam allows 100 per block if the file is uploaded there
MAX_WORD_CHARS = 100
MAX_SPOKEN_CHARS = 200
BUILTIN_PATH = Path(__file__).with_name("pronunciations.json")

# Letters that continue a word: Latin, digits, the Indian scripts from Devanagari to Malayalam
# (including vowel signs, which are not \w in Python's re), plus the zero-width (non-)joiners
# used inside Indic words.
_WORD_CHARS = r"\w\u0900-\u0D7F\u200C\u200D"


class PronunciationError(ValueError):
    pass


def _clean_block(language: str, block: Any) -> dict[str, str]:
    if not isinstance(block, Mapping):
        raise PronunciationError(f"pronunciations.{language} must be an object")
    if len(block) > MAX_ENTRIES_PER_LANGUAGE:
        raise PronunciationError(f"pronunciations.{language} has more than 1000 entries")
    out: dict[str, str] = {}
    for raw_word, raw_spoken in block.items():
        if not isinstance(raw_word, str) or not isinstance(raw_spoken, str):
            raise PronunciationError(f"pronunciations.{language}: entries must be text")
        word, spoken = raw_word.strip(), raw_spoken.strip()
        if not word or not spoken:
            raise PronunciationError(f"pronunciations.{language}: empty word or pronunciation")
        if len(word) > MAX_WORD_CHARS or len(spoken) > MAX_SPOKEN_CHARS:
            raise PronunciationError(f"pronunciations.{language}: entry too long ({word[:20]})")
        out[word] = spoken
    return out


class PronunciationDictionary:
    """Immutable after construction; build a new one (or `merge`) to change it."""

    def __init__(self, entries: Mapping[str, Mapping[str, str]] | None = None) -> None:
        self._entries: dict[str, dict[str, str]] = {
            lang: dict(words) for lang, words in (entries or {}).items() if words
        }

    @classmethod
    def from_mapping(cls, data: Any) -> PronunciationDictionary:
        """Validate a parsed dictionary file ({"pronunciations": {...}})."""
        if not isinstance(data, Mapping) or not isinstance(data.get("pronunciations"), Mapping):
            raise PronunciationError('expected {"pronunciations": {"<language>": {...}}}')
        entries = {}
        for language, block in data["pronunciations"].items():
            if language not in LANGUAGES:
                raise PronunciationError(f"unsupported language {language!r} (use {LANGUAGES})")
            entries[language] = _clean_block(language, block)
        return cls(entries)

    @classmethod
    def load(cls, path: str | Path) -> PronunciationDictionary:
        with Path(path).open(encoding="utf-8") as f:
            return cls.from_mapping(json.load(f))

    @classmethod
    def builtin(cls) -> PronunciationDictionary:
        return cls.load(BUILTIN_PATH)

    def merge(self, other: PronunciationDictionary) -> PronunciationDictionary:
        """A new dictionary: this one with `other` on top (other wins per word)."""
        merged = {lang: dict(words) for lang, words in self._entries.items()}
        for lang, words in other._entries.items():
            merged.setdefault(lang, {}).update(words)
        return PronunciationDictionary(merged)

    def __len__(self) -> int:
        return sum(len(words) for words in self._entries.values())

    def words(self, language: str) -> dict[str, str]:
        return dict(self._entries.get(language, {}))

    @cached_property
    def _patterns(self) -> dict[str, re.Pattern[str]]:
        patterns = {}
        for lang, words in self._entries.items():
            # Longest first, so "Pvt Ltd" wins over "Ltd".
            alternation = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
            patterns[lang] = re.compile(f"(?<![{_WORD_CHARS}])(?:{alternation})(?![{_WORD_CHARS}])")
        return patterns

    def apply(self, text: str, language: str) -> tuple[str, int]:
        """Replace dictionary words in `text`; returns (text, number of replacements)."""
        count = 0
        order = [language] + (["en-IN"] if language != "en-IN" else [])
        for lang in order:
            pattern = self._patterns.get(lang)
            if pattern is None:
                continue
            words = self._entries[lang]

            def spoken_form(m: re.Match[str], words: dict[str, str] = words) -> str:
                return words[m.group(0)]

            text, n = pattern.subn(spoken_form, text)
            count += n
        return text, count


def load_dictionary(extra_path: str = "") -> PronunciationDictionary:
    """Built-in dictionary plus the deployment's own file, if configured. A broken extra file
    is logged and skipped: a bad pronunciation file must never stop calls."""
    dictionary = PronunciationDictionary.builtin()
    if extra_path:
        try:
            dictionary = dictionary.merge(PronunciationDictionary.load(extra_path))
        except (OSError, ValueError) as e:
            log.error("pronunciation dictionary not loaded", extra={"error": str(e)[:200]})
    return dictionary
