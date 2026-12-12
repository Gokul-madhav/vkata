"""What an agent may be configured with. Only vendors, models and voices measured in the Phase 0.5
spike are offered (docs/decisions/0001-voice-vendors.md). Adding one is a catalog change plus a
provider factory in the voice-engine, never free text from the client.
"""

from __future__ import annotations

from typing import Literal

LanguageCode = Literal["en-IN", "hi-IN", "te-IN", "ta-IN", "kn-IN", "ml-IN"]
LANGUAGES: dict[str, str] = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "te-IN": "Telugu",
    "ta-IN": "Tamil",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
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
# Sarvam bulbul:v4-flash voices offered to agents (from docs.sarvam.ai "Bulbul v4 Flash Voices",
# read 2026-12-12). Only styles that suit a phone call are listed; Sarvam has ~225 in all.
# `native` = the language Sarvam made the voice for. `speaks` = languages we let it speak:
# the voice speaks any language it is sent (`target_language_code`), so every Indian voice also
# speaks English, and South Indian voices are borrowed for Tamil and Malayalam, where Sarvam has
# few or no conversational voices of its own (Tamil: ads/narration only, Malayalam: none).
# `gender`: Sarvam does not publish it; set from the voice's name, to confirm by listening.
# `category` = the tab it shows under in the voice picker: conversation (friendly calls),
# service (support, banking, KYC), calling (sales, payment reminders), narration (reading out).
VoiceCategory = Literal["conversation", "service", "calling", "narration"]
_EN = ["en-IN"]
_HI = ["hi-IN", "en-IN"]
_SOUTH = ["en-IN", "te-IN", "ta-IN", "kn-IN", "ml-IN"]
_TA = ["ta-IN", "en-IN", "ml-IN"]


def _v(  # noqa: PLR0917 (one row of the voice table)
    name: str,
    style: str,
    native: str,
    gender: Literal["female", "male"],
    category: VoiceCategory,
    speaks: list[str],
    recommended: bool = False,
) -> dict[str, object]:
    return {
        "name": name,
        "style": style,
        "native": native,
        "gender": gender,
        "category": category,
        "speaks": speaks,
        "recommended": recommended,
    }


VOICE_LIBRARY: dict[str, dict[str, object]] = {
    # English
    "simran_en_conversation": _v(
        "Simran", "conversation", "en-IN", "female", "conversation", _EN, True
    ),
    "zarina_en_conversation": _v("Zarina", "conversation", "en-IN", "female", "conversation", _EN),
    "roopa_en_conversational": _v(
        "Roopa", "conversational", "en-IN", "female", "conversation", _EN
    ),
    "deven_en_conversation": _v("Deven", "conversation", "en-IN", "male", "conversation", _EN),
    "dev_en_conversational": _v(
        "Dev", "conversational", "en-IN", "male", "conversation", _EN, True
    ),
    "simran_en_customer": _v("Simran", "customer", "en-IN", "female", "service", _EN),
    "neha_en_customer": _v("Neha", "customer", "en-IN", "female", "service", _EN, True),
    "shalini_en_customer": _v("Shalini", "customer", "en-IN", "female", "service", _EN),
    "ishita_en_customer": _v("Ishita", "customer", "en-IN", "female", "service", _EN),
    "sanchita_en_insurance": _v("Sanchita", "insurance", "en-IN", "female", "service", _EN),
    "simran_en_sales": _v("Simran", "sales", "en-IN", "female", "calling", _EN),
    "simran_en_recovery": _v("Simran", "payment reminder", "en-IN", "female", "calling", _EN),
    "dev_en_recovery": _v("Dev", "payment reminder", "en-IN", "male", "calling", _EN),
    "rohan_en_recovery": _v("Rohan", "payment reminder", "en-IN", "male", "calling", _EN),
    "shubh_en_recovery": _v("Shubh", "payment reminder", "en-IN", "male", "calling", _EN),
    # Hindi + Hinglish (also speak English)
    "ritu_hi_conversation": _v(
        "Ritu", "conversation", "hi-IN", "female", "conversation", _HI, True
    ),
    "simran_hi_conversation": _v(
        "Simran", "conversation", "hi-IN", "female", "conversation", _HI, True
    ),
    "sarika_hi_conversation": _v("Sarika", "conversation", "hi-IN", "female", "conversation", _HI),
    "kavya_hi_conversational": _v(
        "Kavya", "conversational", "hi-IN", "female", "conversation", _HI
    ),
    "shreya_hi_conversational": _v(
        "Shreya", "conversational", "hi-IN", "female", "conversation", _HI
    ),
    "amit_hi_conversational": _v(
        "Amit", "conversational", "hi-IN", "male", "conversation", _HI, True
    ),
    "rahul_hi_conversational": _v("Rahul", "conversational", "hi-IN", "male", "conversation", _HI),
    "kabir_hi_conversational": _v("Kabir", "conversational", "hi-IN", "male", "conversation", _HI),
    "tarun_hi_conversational": _v("Tarun", "conversational", "hi-IN", "male", "conversation", _HI),
    "ritu_hi_customer": _v("Ritu", "customer", "hi-IN", "female", "service", _HI),
    "aarti_hi_customer": _v("Aarti", "customer", "hi-IN", "female", "service", _HI),
    "sanchita_hi_assistant": _v("Sanchita", "assistant", "hi-IN", "female", "service", _HI),
    "sanchita_hi_kyc": _v("Sanchita", "KYC", "hi-IN", "female", "service", _HI),
    "ritu_hi_banking": _v("Ritu", "banking", "hi-IN", "female", "service", _HI),
    "shubh_hi_customer": _v("Shubh", "customer", "hi-IN", "male", "service", _HI, True),
    "simran_enhi_customer": _v("Simran", "Hinglish customer", "hi-IN", "female", "service", _HI),
    "ishita_enhi_customer": _v("Ishita", "Hinglish customer", "hi-IN", "female", "service", _HI),
    "shubh_enhi_banking": _v("Shubh", "Hinglish banking", "hi-IN", "male", "service", _HI),
    "ritu_hi_sales": _v("Ritu", "sales", "hi-IN", "female", "calling", _HI),
    "simran_hi_sales": _v("Simran", "sales", "hi-IN", "female", "calling", _HI),
    "tarun_hi_sales": _v("Tarun", "sales", "hi-IN", "male", "calling", _HI),
    "aditya_hi_sales": _v("Aditya", "sales", "hi-IN", "male", "calling", _HI),
    "priya_hi_recovery": _v("Priya", "payment reminder", "hi-IN", "female", "calling", _HI),
    "shubh_hi_recovery": _v("Shubh", "payment reminder", "hi-IN", "male", "calling", _HI),
    # Telugu
    "kavitha_te_conversation": _v(
        "Kavitha", "conversation", "te-IN", "female", "conversation", _SOUTH, True
    ),
    "pooja_te_conversation": _v(
        "Pooja", "conversation", "te-IN", "female", "conversation", _SOUTH, True
    ),
    "tarun_te_narration": _v(
        "Tarun", "narration", "te-IN", "male", "narration", ["te-IN", "en-IN"]
    ),
    # Kannada
    "chaitra_kn_conversation": _v(
        "Chaitra", "conversation", "kn-IN", "female", "conversation", _SOUTH, True
    ),
    "chetan_kn_conversation": _v(
        "Chetan", "conversation", "kn-IN", "male", "conversation", _SOUTH, True
    ),
    # Tamil
    "gokul_ta_narration": _v("Gokul", "narration", "ta-IN", "male", "narration", _TA),
    "vijay_ta_narration": _v("Vijay", "narration", "ta-IN", "male", "narration", _TA),
    "aravind_ta_ads": _v("Aravind", "ads", "ta-IN", "male", "calling", _TA),
}
# The default voice per language (first in its list): en/hi/te picked in the spike by listening.
_DEFAULT_VOICE: dict[str, str] = {
    "en-IN": "simran_en_conversation",
    "hi-IN": "ritu_hi_conversation",
    "te-IN": "kavitha_te_conversation",
    "ta-IN": "kavitha_te_conversation",
    "kn-IN": "chaitra_kn_conversation",
    "ml-IN": "kavitha_te_conversation",
}


def _voices_by_language() -> dict[str, list[str]]:
    """language -> voice ids that speak it: default first, then its own voices, then borrowed."""
    out: dict[str, list[str]] = {}
    for lang in LANGUAGES:
        ids = [v for v, d in VOICE_LIBRARY.items() if lang in d["speaks"]]  # type: ignore[operator]
        ids.sort(key=lambda v: (v != _DEFAULT_VOICE[lang], VOICE_LIBRARY[v]["native"] != lang))
        out[lang] = ids
    return out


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
        "voice_details": TTS_VOICE_DETAILS,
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
