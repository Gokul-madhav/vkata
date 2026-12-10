"""Speech preparation layer: makes LLM text ready for the TTS voice (see prepare.py)."""

from __future__ import annotations

from functools import lru_cache

from voice_engine.settings import VoiceSettings
from voice_engine.speech.prepare import SpeechConfig, SpeechPreparer
from voice_engine.speech.pronunciation import PronunciationDictionary, load_dictionary

__all__ = ["SpeechConfig", "SpeechPreparer", "build_preparer", "dictionary_for"]


@lru_cache(maxsize=8)
def dictionary_for(extra_path: str) -> PronunciationDictionary:
    """Loaded once per process (per file path), shared by every call."""
    return load_dictionary(extra_path)


def build_preparer(settings: VoiceSettings, language: str) -> SpeechPreparer | None:
    """The call's speech preparer, or None when SPEECH_PREPROCESSING_ENABLED is off (then the
    TTS gets the LLM text exactly as before this layer existed)."""
    if not settings.speech_preprocessing_enabled:
        return None
    config = SpeechConfig(
        normalization=settings.speech_normalization_enabled,
        english_numbers=settings.speech_numbers_in_english,
        pronunciation=settings.pronunciation_dictionary_enabled,
        max_sentence_chars=settings.speech_max_sentence_chars,
    )
    dictionary = (
        dictionary_for(settings.pronunciation_dictionary_path)
        if settings.pronunciation_dictionary_enabled
        else None
    )
    return SpeechPreparer(config, dictionary, language)
