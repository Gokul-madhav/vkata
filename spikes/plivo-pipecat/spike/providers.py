"""STT / TTS / LLM factories. Vendor chosen per call by CallConfig.

Language codes for Sarvam come from Pipecat docs (verified 2026-11-29). Deepgram and
Cartesia language/model values for Indic languages are UNVERIFIED and are exactly what
this spike is meant to test.
"""

from __future__ import annotations

from typing import Any

from pipecat.transcriptions.language import Language

from spike.config import CallConfig, env

SARVAM_LANG = {
    "en": Language.EN_IN,
    "hi": Language.HI_IN,
    "te": Language.TE_IN,
    "te-en": Language.TE_IN,
}
# Deepgram: "multi" is its multilingual code-switching mode (UNVERIFIED for Telugu-English).
DEEPGRAM_LANG = {"en": "en-IN", "hi": "hi", "te": "te", "te-en": "multi"}
CARTESIA_LANG = {"en": Language.EN, "hi": Language.HI, "te": Language.TE, "te-en": Language.TE}
# bulbul:v4-flash female voices per language (picked from Sarvam's catalogue by name and
# style; samples in results/audio/voices/). SARVAM_TTS_VOICE overrides for every language.
SARVAM_V4_VOICE = {
    "en": "simran_en_conversation",
    "hi": "ritu_hi_conversation",
    "te": "kavitha_te_conversation",
    "te-en": "kavitha_te_conversation",
}


def build_stt(cfg: CallConfig) -> Any:
    if cfg.stt == "sarvam":
        from pipecat.services.sarvam.stt import SarvamSTTService

        return SarvamSTTService(
            api_key=env("SARVAM_API_KEY"),
            mode="codemix" if cfg.language == "te-en" else "transcribe",
            settings=SarvamSTTService.Settings(
                model=env("SARVAM_STT_MODEL", "saaras:v4"),
                language=SARVAM_LANG[cfg.language],
            ),
        )
    if cfg.stt == "deepgram":
        from pipecat.services.deepgram.stt import DeepgramSTTService

        return DeepgramSTTService(
            api_key=env("DEEPGRAM_API_KEY"),
            settings=DeepgramSTTService.Settings(
                model=env("DEEPGRAM_MODEL", "nova-3"),
                language=DEEPGRAM_LANG[cfg.language],
            ),
        )
    raise ValueError(f"unknown STT provider {cfg.stt}")


def build_tts(cfg: CallConfig) -> Any:
    if cfg.tts == "sarvam":
        from pipecat.services.sarvam.tts import SarvamTTSService

        model = env("SARVAM_TTS_MODEL", "bulbul:v4-flash")
        settings: dict[str, Any] = {"model": model, "language": SARVAM_LANG[cfg.language]}
        voice = cfg.voice or env("SARVAM_TTS_VOICE")
        if not voice and model == "bulbul:v4-flash":
            voice = SARVAM_V4_VOICE[cfg.language]
        if voice:
            settings["voice"] = voice
        # Synthesize at the phone-line rate: less data, no resampling. In testing, 24 kHz
        # (Pipecat's default for Sarvam) showed multi-second first-audio delays on later
        # turns of a long-lived socket; 8 kHz stayed ~0.2 s (2026-11-29 probe).
        return SarvamTTSService(
            api_key=env("SARVAM_API_KEY"),
            sample_rate=cfg.sample_rate,
            settings=SarvamTTSService.Settings(**settings),
        )
    if cfg.tts == "cartesia":
        from pipecat.services.cartesia.tts import CartesiaTTSService

        c_settings: dict[str, Any] = {
            "voice": env("CARTESIA_VOICE_ID"),
            "language": CARTESIA_LANG[cfg.language],
        }
        if env("CARTESIA_MODEL"):
            c_settings["model"] = env("CARTESIA_MODEL")
        return CartesiaTTSService(
            api_key=env("CARTESIA_API_KEY"),
            settings=CartesiaTTSService.Settings(**c_settings),
        )
    if cfg.tts == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

        return ElevenLabsTTSService(
            api_key=env("ELEVENLABS_API_KEY"),
            settings=ElevenLabsTTSService.Settings(voice=env("ELEVENLABS_VOICE_ID")),
        )
    raise ValueError(f"unknown TTS provider {cfg.tts}")


def build_llm(cfg: CallConfig, system_instruction: str) -> Any:
    if cfg.llm == "anthropic":
        from pipecat.services.anthropic.llm import AnthropicLLMService

        # A 3-question phone survey needs no reasoning, and thinking adds time before the first
        # spoken word. Haiku 5.5 accepts thinking "disabled" at effort high or below; Sonnet
        # 5.5 rejects it and uses "between_tools" (no up-front thinking); Opus keeps Pipecat's
        # lowest default. ANTHROPIC_THINKING=adaptive|disabled|between_tools overrides.
        model = cfg.llm_model or "claude-opus-5-5"
        auto = {"claude-haiku-5-5": "disabled", "claude-sonnet-5-5": "between_tools"}
        thinking = env("ANTHROPIC_THINKING") or auto.get(model, "")
        extra: dict[str, Any] = {}
        if thinking:
            extra["thinking"] = AnthropicLLMService.ThinkingConfig(type=thinking)
        return AnthropicLLMService(
            api_key=env("ANTHROPIC_API_KEY"),
            settings=AnthropicLLMService.Settings(
                model=model,
                system_instruction=system_instruction,
                max_tokens=1024,
                effort=env("ANTHROPIC_EFFORT", "low"),
                enable_prompt_caching=True,
                **extra,
            ),
        )
    if cfg.llm == "sarvam":
        from pipecat.services.sarvam.llm import SarvamLLMService

        model = cfg.llm_model or "sarvam-105b"
        s_settings: dict[str, Any] = {
            "model": model,
            "system_instruction": system_instruction,
            "temperature": 0.4,
            # Reasoning tokens count against max_tokens: at 200 a turn spent 199 tokens
            # thinking and produced no reply (2026-11-29 test). Keep headroom.
            "max_tokens": 800,
        }
        # -conversations does not accept reasoning_effort (Pipecat docs).
        if model != "sarvam-105b-conversations":
            s_settings["reasoning_effort"] = env("SARVAM_REASONING_EFFORT", "low")
        return SarvamLLMService(
            api_key=env("SARVAM_API_KEY"),
            settings=SarvamLLMService.Settings(**s_settings),
        )
    if cfg.llm == "openai":
        from pipecat.services.openai.llm import OpenAILLMService

        o_settings: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": 0.4,
            "max_tokens": 200,
        }
        if cfg.llm_model:
            o_settings["model"] = cfg.llm_model
        return OpenAILLMService(
            api_key=env("OPENAI_API_KEY"),
            settings=OpenAILLMService.Settings(**o_settings),
        )
    raise ValueError(f"unknown LLM provider {cfg.llm}")
