"""What an agent may be configured with. Only vendors, models and voices measured in the Phase 0.5
spike are offered (docs/decisions/0001-voice-vendors.md). Adding one is a catalog change plus a
provider factory in the voice-engine, never free text from the client.
"""

from __future__ import annotations

from typing import Literal

LanguageCode = Literal["en-IN", "hi-IN", "te-IN"]
LANGUAGES: dict[str, str] = {"en-IN": "English", "hi-IN": "Hindi", "te-IN": "Telugu"}

AmbientSound = Literal[
    "none", "office", "call_centre", "cafe", "quiet_room", "retail", "traffic", "nature"
]
# Background sound mixed quietly under the agent's voice (files in apps/voice-engine/assets).
AMBIENT_SOUNDS: dict[str, str] = {
    "none": "None",
    "office": "Office: phone, typing, quiet paperwork",
    "call_centre": "Call centre: busy floor, murmur of agents",
    "cafe": "Restaurant / café: chatter, clinking plates",
    "quiet_room": "Quiet room: calm room tone, no chatter",
    "retail": "Retail store: store floor, distant voices",
    "traffic": "Traffic: city street, passing vehicles",
    "nature": "Nature: birds chirping, calm outdoors",
}
AudioFormat = Literal["mulaw_8k", "l16_16k"]
AUDIO_FORMATS: dict[str, str] = {
    "mulaw_8k": "μ-law 8 kHz (Plivo default, tested end to end)",
    "l16_16k": "Linear PCM 16 kHz (better STT accuracy; not yet tested with Plivo)",
}

# provider -> model -> label
STT_MODELS: dict[str, dict[str, str]] = {
    "sarvam": {"saaras:v4": "Sarvam Saaras v4 (streaming)"},
}
LLM_MODELS: dict[str, dict[str, str]] = {
    "anthropic": {
        "claude-haiku-5-5": "Claude Haiku 5.5 (fastest, default)",
        "claude-sonnet-5-5": "Claude Sonnet 5.5 (stronger, ~2-3 s slower in hi/te)",
    },
    "sarvam": {"sarvam-105b": "Sarvam 105B (India-hosted, slower first token)"},
    # First-token times measured 2026-12-01 with a Telugu-English prompt.
    "openai": {
        "gpt-5.4-mini": "OpenAI GPT-5.4 mini (fast, ~0.8 s)",
        "gpt-4.1-mini": "OpenAI GPT-4.1 mini (~0.9 s, varies)",
        "gpt-6.2-sol": "OpenAI GPT-6.2 Sol (careful, ~1.1-1.7 s)",
    },
}
TTS_MODELS: dict[str, dict[str, str]] = {
    "sarvam": {"bulbul:v4-flash": "Sarvam Bulbul v4 flash"},
}
# tts model -> language -> voices (first = default). Picked in the spike by listening.
TTS_VOICES: dict[str, dict[str, list[str]]] = {
    "bulbul:v4-flash": {
        "en-IN": ["simran_en_conversation"],
        "hi-IN": ["ritu_hi_conversation"],
        "te-IN": ["kavitha_te_conversation"],
    },
}

DEFAULT_STT = ("sarvam", "saaras:v4")
DEFAULT_LLM = ("anthropic", "claude-haiku-5-5")
DEFAULT_TTS = ("sarvam", "bulbul:v4-flash")

# Models the browser test console can call today (the others come with the voice pipeline).
TEST_CHAT_PROVIDERS = {"anthropic", "openai"}


def default_voice(tts_model: str, language: str) -> str | None:
    voices = TTS_VOICES.get(tts_model, {}).get(language)
    return voices[0] if voices else None


def catalog() -> dict[str, object]:
    """Served to the web app so its dropdowns match what the api accepts."""
    return {
        "languages": [{"code": c, "label": n} for c, n in LANGUAGES.items()],
        "audio_formats": [{"code": c, "label": n} for c, n in AUDIO_FORMATS.items()],
        "ambient_sounds": [{"code": c, "label": n} for c, n in AMBIENT_SOUNDS.items()],
        "stt": _models(STT_MODELS),
        "llm": _models(LLM_MODELS),
        "tts": _models(TTS_MODELS),
        "voices": TTS_VOICES,
        "defaults": {
            "stt": {"provider": DEFAULT_STT[0], "model": DEFAULT_STT[1]},
            "llm": {"provider": DEFAULT_LLM[0], "model": DEFAULT_LLM[1]},
            "tts": {"provider": DEFAULT_TTS[0], "model": DEFAULT_TTS[1]},
        },
        "test_chat_providers": sorted(TEST_CHAT_PROVIDERS),
    }


def _models(table: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    return [
        {"provider": p, "model": m, "label": label}
        for p, models in table.items()
        for m, label in models.items()
    ]
