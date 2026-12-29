"""voice-engine settings (environment variables, see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr

from shared_schemas.settings import BaseServiceSettings


class VoiceSettings(BaseServiceSettings):
    service_name: str = "voice-engine"
    # Capacity per task; /ready reports 503 at the limit so the load balancer stops routing.
    max_sessions_per_task: int = Field(default=20, ge=1)
    # Seconds to wait for live calls on shutdown (voice-engine.md section on draining). Calls
    # still running then hear the goodbye and end with reason `shutdown`.
    drain_timeout_s: float = 900.0
    public_voice_ws_url: str = ""
    api_internal_url: str = "http://localhost:8000"
    # Shared with the api: signs the service tokens for /internal/v1 (ADR 0006).
    internal_service_secret: SecretStr = SecretStr("local-dev-only-internal-secret-change-me-00")
    api_timeout_s: float = 2.0
    # Opening the voice session when the call connects: the caller hears a short pause while
    # it waits, but a timeout here hangs up the call, so it gets far more room than 2 s.
    api_session_timeout_s: float = Field(default=8.0, ge=1.0, le=30.0)
    # Pipecat's own log level (loguru). Never DEBUG in shared environments: it logs transcripts.
    pipecat_log_level: str = "WARNING"

    # ---- vendors (ADR 0001) ----
    sarvam_api_key: SecretStr = SecretStr("")  # STT saaras:v4, TTS bulbul:v4-flash
    anthropic_api_key: SecretStr = SecretStr("")  # realtime LLM (Claude Haiku 5.5)
    openai_api_key: SecretStr = SecretStr("")  # optional realtime LLM (GPT models)
    # Second LLM tried when the agent's LLM fails for good ("provider:model"; empty = none).
    # Sarvam is a different vendor, so an Anthropic outage doesn't take both down.
    llm_fallback: str = "sarvam:sarvam-105b"

    # ---- turn taking (ADR 0001: VAD 0.2 s + speech timeout 0.4 s measured best) ----
    vad_stop_secs: float = Field(default=0.2, ge=0.1, le=1.5)
    # Voice must last this long, be this likely speech and this loud before it counts
    # (Pipecat defaults 0.2 s / 0.7 / 0.6): short noises and far-away voices are ignored.
    vad_start_secs: float = Field(default=0.3, ge=0.1, le=1.0)
    vad_confidence: float = Field(default=0.7, ge=0.3, le=0.95)
    vad_min_volume: float = Field(default=0.6, ge=0.0, le=1.0)
    # While the agent speaks, the caller must say this many words (as transcribed) to
    # interrupt it. Background voices (a video, people nearby) no longer cut the agent off
    # on a sound alone. 1 = the old behaviour (any voice interrupts).
    barge_in_min_words: int = Field(default=3, ge=1, le=10)
    # 0.3 s since 2026-12-20: 0.1 s faster. Raise it if the agent cuts people off.
    turn_speech_timeout_s: float = Field(default=0.3, ge=0.1, le=2.0)
    # Ask the LLM as soon as the words are known, during the wait above, and hold the reply
    # until the wait is over (conversation/early_reply.py). Off = ask only after the wait.
    early_reply_enabled: bool = True

    # ---- conversation control ----
    tool_timeout_s: float = Field(default=4.0, ge=0.5, le=20)
    # No agent audio this long after the caller finished: say a holding phrase; twice: end.
    dead_air_s: float = Field(default=4.0, ge=1.0, le=20)
    # Before max duration, the agent is told to wrap up this many seconds early.
    wrap_up_warning_s: int = Field(default=30, ge=5, le=120)
    # Transcript/metric batches are posted to the api this often (and at the end).
    flush_interval_s: float = Field(default=5.0, ge=0.5, le=60)
    # Long calls: older turns are summarised once the context passes this many tokens.
    context_summary_tokens: int = Field(default=6000, ge=1000)

    # ---- natural speech (voice_engine/speech, conversation/tools.py) ----
    # Extra phone-conversation rules added to every agent's system prompt at call time.
    human_like_responses_enabled: bool = True
    # Master switch of the speech preparation layer between the LLM and the TTS. Off = the TTS
    # gets the LLM text exactly as before (the rollback switch).
    speech_preprocessing_enabled: bool = True
    # Numbers, money, dates, times, units -> spoken words (English); symbols -> native words
    # (Hindi/Telugu keep digits for Sarvam to read).
    speech_normalization_enabled: bool = True
    # Hindi/Telugu calls say numbers in English words, as Indian callers do ("five thousand
    # రూపాయలు", "nine eight four..."). Off = Sarvam reads digits in the call's language.
    speech_numbers_in_english: bool = True
    pronunciation_dictionary_enabled: bool = True
    # Optional extra dictionary on top of the built-in one, in Sarvam's JSON format.
    pronunciation_dictionary_path: str = ""
    # A spoken sentence longer than this is split at its own comma nearest the middle.
    speech_max_sentence_chars: int = Field(default=220, ge=0, le=2000)

    # ---- streaming speech delivery (voice_engine/delivery, docs/speech-delivery.md) ----
    # Sarvam's WebSocket streaming TTS (default). Off = Sarvam's HTTP API, one request per
    # text chunk (the rollback switch; slower first audio).
    # How long Sarvam may go quiet in the middle of a reply before the reply counts as done.
    tts_stop_timeout_s: float = Field(default=8.0, ge=2.0, le=20.0)
    tts_streaming_enabled: bool = True
    # How LLM text is cut before the voice: "first_phrase" (default: the start of each reply
    # goes at the first , ; : once long enough, or after the wait below; the rest in sentences),
    # "sentence", "phrase" (every piece) or "token" (every token).
    tts_aggregation_mode: Literal["sentence", "phrase", "first_phrase", "token"] = "first_phrase"
    # Characters Sarvam buffers before it starts speaking (its min_buffer_size, 30-200) and
    # the shortest phrase the "phrase" mode sends.
    tts_min_chunk_size: int = Field(default=30, ge=30, le=200)
    # Longest piece sent at once (Sarvam's max_chunk_length, 50-500); longer text is cut at a
    # word boundary, never inside a word.
    tts_max_chunk_size: int = Field(default=150, ge=50, le=500)
    # "phrase" mode: text waiting this long (and at least the minimum size) is sent at the
    # next word boundary. 0 (default) = no time limit: a cut in the middle of a phrase is heard
    # as a break in the melody of the voice (Sarvam: "audible as a seam").
    tts_max_aggregation_wait_ms: int = Field(default=0, ge=0, le=10000)
    # Most seconds of agent audio one reply may hold before extra audio is dropped (memory
    # bound per call; a normal reply is well under 30 s).
    tts_audio_buffer_limit: float = Field(default=60.0, ge=5.0, le=600.0)
    # Extra silence between two sentences of a reply (Bulbul v4 flash leaves only ~0.15 s, which
    # sounds like reading). 0 = off.
    tts_sentence_pause_ms: int = Field(default=200, ge=0, le=1000)
    # The caller may talk over the agent (stops its audio). Off = the agent always finishes.
    # Sarvam opens every reply with 0.1-0.2 s of silence: skip it, so the caller waits less.
    tts_trim_start_silence: bool = True
    tts_barge_in_enabled: bool = True

    # ---- line health (delivery/line_monitor.py) ----
    # No sound from the caller's side for this long is logged as a frozen line (Plivo sends
    # audio all the time, also when the caller is silent).
    line_freeze_s: float = Field(default=1.0, ge=0.2, le=10.0)

    # ---- browser voice test (agent console) ----
    browser_test_enabled: bool = True
    # Browsers that may open /ws/browser-test (comma-separated origins; WebSockets ignore CORS).
    browser_test_origins: str = "http://localhost:5173,http://localhost:5174"

    @property
    def browser_origins(self) -> frozenset[str]:
        return frozenset(o.strip() for o in self.browser_test_origins.split(",") if o.strip())


@lru_cache
def get_settings() -> VoiceSettings:
    return VoiceSettings()
