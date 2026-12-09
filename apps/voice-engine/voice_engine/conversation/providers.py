"""STT / LLM / TTS services built from the agent's provider choices (ADR 0001).

A thin factory around Pipecat's own services: we only construct and configure them. Adding a
vendor is a catalog entry in the api plus a branch here. Unknown choices raise
`ProviderConfigError`, which the session turns into a clean refusal before any audio.
"""

from __future__ import annotations

from typing import Any

from pipecat.pipeline.llm_switcher import LLMSwitcher
from pipecat.pipeline.service_switcher import ServiceSwitcherStrategyFailover
from pipecat.services.anthropic.llm import AnthropicLLMService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language

from voice_engine.conversation.agent import AgentRuntime, ProviderChoice
from voice_engine.settings import VoiceSettings

SARVAM_LANGUAGE = {"en-IN": Language.EN_IN, "hi-IN": Language.HI_IN, "te-IN": Language.TE_IN}
# Haiku 5.5 accepts thinking "disabled" (ADR 0001); Sonnet 5.5 rejects it and uses
# "between_tools" (no thinking before the first spoken word).
ANTHROPIC_THINKING = {"claude-haiku-5-5": "disabled", "claude-sonnet-5-5": "between_tools"}
# OpenAI: reasoning off where the model allows it (measured 2026-12-01: gpt-5.4-mini first token
# ~0.75 s with "none"); gpt-6.2-sol rejects "none"/"minimal", so it runs on its default.
OPENAI_REASONING = {"gpt-5.4-mini": "none"}
LLM_MAX_TOKENS = 400  # a spoken reply is one or two sentences; tool calls need some room


class ProviderConfigError(Exception):
    pass


def _key(secret: Any, name: str) -> str:
    value = str(secret.get_secret_value())
    if not value:
        raise ProviderConfigError(f"{name} is not set on the voice-engine")
    return value


def build_stt(agent: AgentRuntime, settings: VoiceSettings, sample_rate: int) -> Any:
    choice = agent.stt
    if choice.provider == "sarvam":
        # One language: pin it (more accurate). Several: let saaras auto-detect per utterance.
        language = SARVAM_LANGUAGE.get(agent.language) if len(agent.languages) == 1 else None
        stt_settings: dict[str, Any] = {"model": choice.model}
        if language is not None:
            stt_settings["language"] = language
        return SarvamSTTService(
            api_key=_key(settings.sarvam_api_key, "SARVAM_API_KEY"),
            sample_rate=sample_rate,
            settings=SarvamSTTService.Settings(**stt_settings),
        )
    raise ProviderConfigError(f"unknown STT provider {choice.label}")


def build_tts(
    agent: AgentRuntime,
    settings: VoiceSettings,
    sample_rate: int,
    text_transforms: list[tuple[str, Any]] | None = None,
) -> Any:
    """`text_transforms` (the speech preparation layer) change only the text sent to the
    voice; the transcript and LLM context keep the text as the LLM wrote it."""
    choice = agent.tts
    if choice.provider == "sarvam":
        tts_settings: dict[str, Any] = {
            "model": choice.model,
            "language": SARVAM_LANGUAGE.get(agent.language, Language.EN_IN),
            "pace": agent.speaking_speed,
        }
        if agent.voice:
            tts_settings["voice"] = agent.voice
        # Synthesise at the line rate: no resampling, and 24 kHz showed multi-second first
        # audio on later turns of a long-lived socket in the spike (ADR 0001).
        return SarvamTTSService(
            api_key=_key(settings.sarvam_api_key, "SARVAM_API_KEY"),
            sample_rate=sample_rate,
            settings=SarvamTTSService.Settings(**tts_settings),
            text_transforms=text_transforms or None,
        )
    raise ProviderConfigError(f"unknown TTS provider {choice.label}")


def _llm(choice: ProviderChoice, system_prompt: str, settings: VoiceSettings) -> Any:
    if choice.provider == "anthropic":
        extra: dict[str, Any] = {}
        thinking = ANTHROPIC_THINKING.get(choice.model)
        if thinking:
            extra["thinking"] = AnthropicLLMService.ThinkingConfig(type=thinking)
        return AnthropicLLMService(
            api_key=_key(settings.anthropic_api_key, "ANTHROPIC_API_KEY"),
            settings=AnthropicLLMService.Settings(
                model=choice.model,
                system_instruction=system_prompt,
                max_tokens=LLM_MAX_TOKENS,
                effort="low",
                enable_prompt_caching=True,
                **extra,
            ),
        )
    if choice.provider == "sarvam":
        return SarvamLLMService(
            api_key=_key(settings.sarvam_api_key, "SARVAM_API_KEY"),
            settings=SarvamLLMService.Settings(
                model=choice.model,
                system_instruction=system_prompt,
                temperature=0.4,
                # Reasoning tokens count against max_tokens (spike: 200 gave empty replies).
                max_tokens=800,
                reasoning_effort="low",
            ),
        )
    if choice.provider == "openai":
        request_extra: dict[str, Any] = {}
        if effort := OPENAI_REASONING.get(choice.model):
            request_extra["reasoning_effort"] = effort
        return OpenAILLMService(
            api_key=_key(settings.openai_api_key, "OPENAI_API_KEY"),
            settings=OpenAILLMService.Settings(
                model=choice.model,
                system_instruction=system_prompt,
                max_completion_tokens=LLM_MAX_TOKENS,
                extra=request_extra,
            ),
        )
    raise ProviderConfigError(f"unknown LLM provider {choice.label}")


def fallback_choice(agent: AgentRuntime, settings: VoiceSettings) -> ProviderChoice | None:
    provider, sep, model = settings.llm_fallback.partition(":")
    if not sep or not provider or not model:
        return None
    choice = ProviderChoice(provider, model)
    if choice == agent.llm:
        return None
    key = {
        "sarvam": settings.sarvam_api_key,
        "openai": settings.openai_api_key,
    }.get(provider, settings.anthropic_api_key)
    return choice if key.get_secret_value() else None


def build_llm(agent: AgentRuntime, settings: VoiceSettings, system_prompt: str) -> Any:
    """The agent's LLM, behind a failover switcher when a fallback is configured: if the
    primary reports it can no longer work, the next turn goes to the fallback."""
    primary = _llm(agent.llm, system_prompt, settings)
    backup = fallback_choice(agent, settings)
    if backup is None:
        return primary
    return LLMSwitcher(
        llms=[primary, _llm(backup, system_prompt, settings)],
        strategy_type=ServiceSwitcherStrategyFailover,
    )


def tts_language_update(agent: AgentRuntime, language: str) -> Any:
    """Settings delta that moves the TTS to `language` and that language's voice mid-call."""
    if agent.tts.provider != "sarvam":
        raise ProviderConfigError(f"unknown TTS provider {agent.tts.label}")
    delta: dict[str, Any] = {"language": SARVAM_LANGUAGE.get(language, Language.EN_IN)}
    if voice := agent.voices.get(language):
        delta["voice"] = voice
    return SarvamTTSService.Settings(**delta)
