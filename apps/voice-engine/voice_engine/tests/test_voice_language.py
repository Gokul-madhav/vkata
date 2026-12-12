"""Multilingual agents speak each reply in that reply's own voice (voice_language.py)."""

from __future__ import annotations

from typing import Any

from pipecat.frames.frames import (
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.tests.utils import run_test

from voice_engine.conversation.agent import parse_agent
from voice_engine.conversation.providers import tts_language_update
from voice_engine.conversation.voice_language import VoiceLanguageSwitcher, detect_language

ALL = ("en-IN", "te-IN", "hi-IN")


def test_detects_the_script_of_a_reply() -> None:
    assert detect_language("हाँ जी, बिल्कुल!", ALL, final=False) == "hi-IN"
    assert detect_language("అవునండి, ఉంది.", ALL, final=False) == "te-IN"
    assert detect_language("Sure, there is.", ALL, final=False) == "en-IN"
    # Mixed: English words inside a Hindi reply stay Hindi.
    assert detect_language("OK, Greenleaf में pool है", ALL, final=False) == "hi-IN"
    # Too little to tell yet; at the end of the reply, English.
    assert detect_language("OK, ", ALL, final=False) is None
    assert detect_language("OK", ALL, final=True) == "en-IN"
    # A language the agent doesn't speak never switches the voice.
    assert detect_language("हाँ जी", ("en-IN", "te-IN"), final=True) is None
    assert detect_language("  ", ALL, final=True) is None


def test_detects_tamil_kannada_and_malayalam() -> None:
    south = ("en-IN", "ta-IN", "kn-IN", "ml-IN")
    assert detect_language("சரி, புரிஞ்சுது.", south, final=False) == "ta-IN"
    assert detect_language("ಸರಿ, ಗೊತ್ತಾಯ್ತು.", south, final=False) == "kn-IN"
    assert detect_language("ശരി, മനസ്സിലായി.", south, final=False) == "ml-IN"
    # English words inside a Tamil reply stay Tamil.
    assert detect_language("OK, site visit எப்போ?", south, final=False) == "ta-IN"
    # Kannada script is next to Telugu in Unicode but is never taken for Telugu.
    assert detect_language("ಸರಿ", ("en-IN", "te-IN"), final=True) is None


def test_english_bits_in_a_telugu_call_keep_the_telugu_voice() -> None:
    te = {"current": "te-IN"}
    assert detect_language("Okay, super!", ALL, final=True, **te) == "te-IN"
    assert detect_language("Okay, super! ", ALL, final=False, **te) is None  # wait for more
    assert detect_language("Okay, super! site visit కి", ALL, final=False, **te) == "te-IN"
    long_english = "Sure, I can explain everything about the project in English."
    assert detect_language(long_english, ALL, final=False, **te) == "en-IN"


def _switcher(changes: list[str]) -> VoiceLanguageSwitcher:
    return VoiceLanguageSwitcher(
        languages=ALL,
        initial="en-IN",
        make_update=lambda lang: {"language": lang},
        on_change=changes.append,
    )


async def test_switches_voice_before_a_hindi_reply_and_back() -> None:
    changes: list[str] = []
    frames: list[Any] = [
        LLMFullResponseStartFrame(),
        LLMTextFrame(text="OK, "),
        LLMTextFrame(text="बिल्कुल"),
        LLMTextFrame(text=" है।"),
        LLMFullResponseEndFrame(),
        LLMFullResponseStartFrame(),
        LLMTextFrame(text="Sure, the swimming pool is on the thirtieth floor of the tower."),
        LLMFullResponseEndFrame(),
    ]
    down, _ = await run_test(
        _switcher(changes),
        frames_to_send=frames,
        expected_down_frames=[
            LLMFullResponseStartFrame,
            TTSUpdateSettingsFrame,  # before any Hindi text reaches the TTS
            LLMTextFrame,
            LLMTextFrame,
            LLMTextFrame,
            LLMFullResponseEndFrame,
            LLMFullResponseStartFrame,
            TTSUpdateSettingsFrame,
            LLMTextFrame,
            LLMFullResponseEndFrame,
        ],
    )
    assert changes == ["hi-IN", "en-IN"]
    texts = [f.text for f in down if isinstance(f, LLMTextFrame)]
    english = "Sure, the swimming pool is on the thirtieth floor of the tower."
    assert texts == ["OK, ", "बिल्कुल", " है।", english]


async def test_fixed_lines_switch_too_and_same_language_sends_nothing() -> None:
    changes: list[str] = []
    await run_test(
        _switcher(changes),
        frames_to_send=[
            TTSSpeakFrame(text="Hello, this is Kavya."),
            TTSSpeakFrame(text="నమస్కారం!"),
            TTSSpeakFrame(text="మీరు ఇంకా లైన్‌లో ఉన్నారా?"),
        ],
        expected_down_frames=[TTSSpeakFrame, TTSUpdateSettingsFrame, TTSSpeakFrame, TTSSpeakFrame],
    )
    assert changes == ["te-IN"]


def test_tts_update_uses_that_languages_voice() -> None:
    agent = parse_agent(
        {
            "organization_id": "00000000-0000-4000-8000-000000000001",
            "agent_id": "00000000-0000-4000-8000-000000000002",
            "agent_version_id": None,
            "version_no": None,
            "name": "Kavya",
            "system_prompt": "x",
            "config": {
                "languages": ["en-IN", "te-IN"],
                "voices": {"en-IN": "simran_en_conversation", "te-IN": "kavitha_te_conversation"},
            },
        }
    )
    delta = tts_language_update(agent, "te-IN")
    assert delta.voice == "kavitha_te_conversation"
    assert str(delta.language.value) == "te-IN"
