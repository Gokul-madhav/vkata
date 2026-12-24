"""What an agent may be configured with. Only vendors and models measured in the Phase 0.5 spike
are offered (docs/decisions/0001-voice-vendors.md), with every voice of the TTS
model. Adding one is a catalog change plus a provider factory in the voice-engine, never free
text from the client.
"""

from __future__ import annotations

from typing import Literal

from app.modules.agents.sarvam_voices import RECOMMENDED, voice_library

# Every language Sarvam's voices speak (bulbul:v4-flash). Odia is "od-IN", as in Sarvam's TTS.
LanguageCode = Literal[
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
]
LANGUAGES: dict[str, str] = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "te-IN": "Telugu",
    "ta-IN": "Tamil",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
}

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
# Every Sarvam voice may be used for every agent language, so one voice can speak for a whole
# agent whatever its languages are (ids, styles and recommendations: sarvam_voices.py).
VOICE_LIBRARY: dict[str, dict[str, object]] = voice_library()
# The default voice per language (first in its list): en/hi/te picked in the spike by listening.
# The others are Sarvam's own voices for that language, not yet checked by a native listener.
_DEFAULT_VOICE: dict[str, str] = {
    "en-IN": "simran_en_conversation",
    "hi-IN": "ritu_hi_conversation",
    "te-IN": "kavitha_te_conversation",
    "ta-IN": "nila_ta_customer",
    "kn-IN": "chaitra_kn_conversation",
    "ml-IN": "nimisha_ml_companion",
    "bn-IN": "roopa_bn_conversational",
    "mr-IN": "ishita_mr_conversational",
    "gu-IN": "pooja_gu_conversational",
    "pa-IN": "anand_pa_conversation",
    "od-IN": "ipsita_or_customer",
}


def _voices_by_language() -> dict[str, list[str]]:
    """language -> voice ids that speak it: default, recommended, its own voices, then the rest."""
    return {
        lang: sorted(
            VOICE_LIBRARY,
            key=lambda v: (
                v != _DEFAULT_VOICE[lang],
                lang not in RECOMMENDED.get(v, []),
                VOICE_LIBRARY[v]["native"] != lang,
            ),
        )
        for lang in LANGUAGES
    }


# tts model -> language -> voices (first = default). Validation and the catalog both use this.
TTS_VOICES: dict[str, dict[str, list[str]]] = {"bulbul:v4-flash": _voices_by_language()}
# tts model -> voice id -> details shown in the voice picker.
TTS_VOICE_DETAILS: dict[str, dict[str, dict[str, object]]] = {"bulbul:v4-flash": VOICE_LIBRARY}

DEFAULT_STT = ("sarvam", "saaras:v4")
DEFAULT_LLM = ("anthropic", "claude-haiku-5-5")
DEFAULT_TTS = ("sarvam", "bulbul:v4-flash")

# Models the browser test console can call today (the others come with the voice pipeline).
TEST_CHAT_PROVIDERS = {"anthropic", "openai"}


def default_voice(tts_model: str, language: str) -> str | None:
    voices = TTS_VOICES.get(tts_model, {}).get(language)
    return voices[0] if voices else None


def catalog(chosen: dict[str, dict[str, str]]) -> dict[str, object]:
    """Served to the web app so its dropdowns match what the api accepts. Models: only the ones
    the platform admin chose (agents/platform.py), so businesses have nothing to pick."""
    return {
        "languages": [{"code": c, "label": n} for c, n in LANGUAGES.items()],
        "audio_formats": [{"code": c, "label": n} for c, n in AUDIO_FORMATS.items()],
        "ambient_sounds": [{"code": c, "label": n} for c, n in AMBIENT_SOUNDS.items()],
        **{role: [{**choice, "label": "Standard"}] for role, choice in chosen.items()},
        "voices": TTS_VOICES,
        "voice_details": TTS_VOICE_DETAILS,
        "defaults": chosen,
        "test_chat_providers": sorted(TEST_CHAT_PROVIDERS),
    }


def model_options() -> dict[str, list[dict[str, str]]]:
    """Every model on offer, for the platform admin only."""
    return {"stt": _models(STT_MODELS), "llm": _models(LLM_MODELS), "tts": _models(TTS_MODELS)}


def _models(table: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    return [
        {"provider": p, "model": m, "label": label}
        for p, models in table.items()
        for m, label in models.items()
    ]
