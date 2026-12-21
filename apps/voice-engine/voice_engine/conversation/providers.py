"""STT / LLM / TTS services built from the agent's provider choices (ADR 0001).

A thin factory around Pipecat's own services: we only construct and configure them. Adding a
vendor is a catalog entry in the api plus a branch here. Unknown choices raise
`ProviderConfigError`, which the session turns into a clean refusal before any audio.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import aiohttp
from pipecat.pipeline.llm_switcher import LLMSwitcher
from pipecat.pipeline.service_switcher import ServiceSwitcherStrategyFailover
from pipecat.services.anthropic.llm import AnthropicLLMService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamHttpTTSService, SarvamTTSService
from pipecat.services.tts_service import TextAggregationMode
from pipecat.transcriptions.language import Language

from voice_engine.conversation.agent import AgentRuntime, ProviderChoice
from voice_engine.conversation.keyterms import stt_keyterms
from voice_engine.delivery.aggregation import DeliveryTextAggregator
from voice_engine.settings import VoiceSettings

SARVAM_LANGUAGE = {
    "en-IN": Language.EN_IN,
    "hi-IN": Language.HI_IN,
    "te-IN": Language.TE_IN,
    "ta-IN": Language.TA_IN,
    "kn-IN": Language.KN_IN,
    "ml-IN": Language.ML_IN,
}
# Haiku 5.5 accepts thinking "disabled" (ADR 0001); Sonnet 5.5 rejects it and uses
# "between_tools" (no thinking before the first spoken word).
ANTHROPIC_THINKING = {"claude-haiku-5-5": "disabled", "claude-sonnet-5-5": "between_tools"}
# OpenAI: reasoning off where the model allows it (measured 2026-12-01: gpt-5.4-mini first token
# ~0.75 s with "none"); gpt-6.2-sol rejects "none"/"minimal", so it runs on its default.
OPENAI_REASONING = {"gpt-5.4-mini": "none"}
# Telugu, Tamil, Kannada and Malayalam pack many syllables into one long word. Sarvam's pace
# speeds every syllable up evenly, so at 1.25x these words come out rushed while English and
# Hindi still sound fine. For these languages only part of a speed-up is passed on
# (1.25 -> 1.15, 1.5 -> 1.3, 2.0 -> 1.6). Slowing down is passed on unchanged.
LONG_WORD_LANGUAGES = frozenset({"te-IN", "ta-IN", "kn-IN", "ml-IN"})
LONG_WORD_SPEEDUP_SHARE = 0.6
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
        # Place names, project names and options from the agent: hints so Sarvam hears
        # "Ameerpet" as Ameerpet. saaras:v4 only; other models get none.
        keyterms = stt_keyterms(agent.raw) if choice.model.startswith("saaras:v4") else []
        return SarvamSTTService(
            api_key=_key(settings.sarvam_api_key, "SARVAM_API_KEY"),
            sample_rate=sample_rate,
            keyterms=keyterms or None,
            settings=SarvamSTTService.Settings(**stt_settings),
        )
    raise ProviderConfigError(f"unknown STT provider {choice.label}")


def tts_pace(agent: AgentRuntime) -> float:
    """The pace sent to Sarvam for the agent's chosen speaking speed (see LONG_WORD_LANGUAGES).
    One pace serves the whole call, so a mixed agent that speaks any long-word language gets
    the gentler speed-up."""
    speed = agent.speaking_speed
    if speed <= 1.0 or not LONG_WORD_LANGUAGES.intersection(agent.languages):
        return speed
    return round(1.0 + (speed - 1.0) * LONG_WORD_SPEEDUP_SHARE, 2)


def build_tts(
    agent: AgentRuntime,
    settings: VoiceSettings,
    sample_rate: int,
    text_transforms: list[tuple[str, Any]] | None = None,
    on_phrase: Callable[[], None] | None = None,
) -> Any:
    """`text_transforms` (the speech preparation layer) change only the text sent to the
    voice; the transcript and LLM context keep the text as the LLM wrote it.

    Streaming delivery (docs/speech-delivery.md): LLM text is cut into sentences (or phrases)
    by `DeliveryTextAggregator` and sent to Sarvam's WebSocket as each piece completes; Sarvam
    starts speaking once `tts_min_chunk_size` characters are buffered. `on_phrase` is told
    each time a piece is cut (timing only)."""
    choice = agent.tts
    if choice.provider != "sarvam":
        raise ProviderConfigError(f"unknown TTS provider {choice.label}")
    tts_settings: dict[str, Any] = {
        "model": choice.model,
        "language": SARVAM_LANGUAGE.get(agent.language, Language.EN_IN),
        "pace": tts_pace(agent),
    }
    if agent.voice:
        tts_settings["voice"] = agent.voice
    token_mode = settings.tts_aggregation_mode == "token"
    common: dict[str, Any] = {
        "api_key": _key(settings.sarvam_api_key, "SARVAM_API_KEY"),
        # Synthesise at the line rate: no resampling, and 24 kHz showed multi-second first
        # audio on later turns of a long-lived socket in the spike (ADR 0001).
        "sample_rate": sample_rate,
        "text_transforms": text_transforms or None,
        "text_aggregation_mode": (
            TextAggregationMode.TOKEN if token_mode else TextAggregationMode.SENTENCE
        ),
        # Sentences reach Sarvam with their spaces trimmed; without this its buffer reads
        # "Hello!How are you?" and the pause between sentences can be lost.
        "append_trailing_space": True,
    }
    if settings.tts_streaming_enabled:
        tts: Any = SarvamTTSService(
            settings=SarvamTTSService.Settings(
                **tts_settings,
                # Sarvam's own buffer (30-200 chars): it waits for this much text (or a flush)
                # before speaking. Pipecat's default 50 held short first sentences back.
                min_buffer_size=settings.tts_min_chunk_size,
                max_chunk_length=settings.tts_max_chunk_size,
            ),
            # Sarvam's audio carries no reply ID, so Pipecat ends a reply after this much
            # quiet from Sarvam. Its default (3 s) ended long replies early when one sentence
            # came back slowly: the late sentence then played after the turn was over.
            # A reply still ends at once on Sarvam's own "final" event.
            stop_frame_timeout_s=settings.tts_stop_timeout_s,
            **common,
        )
    else:
        tts = _SarvamHttpTTS(settings=_SarvamHttpTTS.Settings(**tts_settings), **common)
    if not token_mode:
        aggregator = DeliveryTextAggregator(
            mode=settings.tts_aggregation_mode,  # type: ignore[arg-type]
            min_chars=settings.tts_min_chunk_size,
            max_chars=settings.tts_max_chunk_size,
            max_wait_ms=settings.tts_max_aggregation_wait_ms,
            language=tts._text_aggregator.language,
            on_piece=on_phrase,
        )
        tts._text_aggregator = aggregator  # Pipecat 1.17 builds its own; ours extends it
    return tts


class _SarvamHttpTTS(SarvamHttpTTSService):
    """Sarvam's HTTP TTS with its own HTTP session for the call (TTS_STREAMING_ENABLED=false)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(aiohttp_session=None, **kwargs)  # type: ignore[arg-type]

    async def setup(self, setup: Any) -> None:
        await super().setup(setup)
        self._session = aiohttp.ClientSession()

    async def cleanup(self) -> None:
        await super().cleanup()  # type: ignore[no-untyped-call]
        session: aiohttp.ClientSession | None = getattr(self, "_session", None)
        if session is not None and not session.closed:
            await session.close()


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
