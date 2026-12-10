"""Which voices may cut the agent off (barge-in)."""

from __future__ import annotations

from pipecat.turns.user_start import (
    MinWordsUserTurnStartStrategy,
    TranscriptionUserTurnStartStrategy,
)
from pydantic import SecretStr

from voice_engine.conversation.session import turn_start_strategies
from voice_engine.settings import VoiceSettings


def settings(**overrides: object) -> VoiceSettings:
    return VoiceSettings(environment="test", sarvam_api_key=SecretStr("sk-test"), **overrides)  # type: ignore[arg-type]


def test_background_voices_need_real_words_to_interrupt() -> None:
    words = turn_start_strategies(settings(barge_in_min_words=3))
    assert words is not None and isinstance(words[0], MinWordsUserTurnStartStrategy)
    assert words[0]._min_words == 3


def test_one_word_keeps_pipecat_defaults_and_barge_in_off_never_interrupts() -> None:
    assert turn_start_strategies(settings(barge_in_min_words=1)) is None
    off = turn_start_strategies(settings(tts_barge_in_enabled=False))
    assert off is not None and isinstance(off[1], TranscriptionUserTurnStartStrategy)
