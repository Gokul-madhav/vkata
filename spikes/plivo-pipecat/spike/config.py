"""Spike configuration: environment defaults plus per-call overrides.

Per-call overrides let one running server test every combination in the benchmark
matrix (STT x TTS x LLM x audio format x language) without restarting.
"""

from __future__ import annotations

import base64
import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, replace
from typing import Literal

from dotenv import load_dotenv

load_dotenv(override=False)

AudioFormat = Literal["mulaw8k", "l16_16k", "web16k"]
LanguageCode = Literal["en", "hi", "te", "te-en"]
SttProvider = Literal["sarvam", "deepgram"]
TtsProvider = Literal["sarvam", "cartesia", "elevenlabs"]
LlmProvider = Literal["anthropic", "sarvam", "openai"]

AUDIO_FORMATS: dict[str, tuple[str, int]] = {
    # name -> (Plivo <Stream> contentType, sample rate)
    "mulaw8k": ("audio/x-mulaw;rate=8000", 8000),
    "l16_16k": ("audio/x-l16;rate=16000", 16000),
    "web16k": ("", 16000),  # browser call page (spike/web_serializer.py), not Plivo
}
LANGUAGES = ("en", "hi", "te", "te-en")
STT_PROVIDERS = ("sarvam", "deepgram")
TTS_PROVIDERS = ("sarvam", "cartesia", "elevenlabs")
LLM_PROVIDERS = ("anthropic", "sarvam", "openai")
TURN_STRATEGIES = ("timeout", "smart")
AGENTS = ("realestate", "survey")  # realestate = website-lead callback; survey = 3-question test
LEAD_FIELDS = ("name", "bhk", "area", "budget")
BHK_OPTIONS = ("1BHK", "2BHK", "3BHK", "")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def env_float(name: str, default: float) -> float:
    raw = env(name)
    return float(raw) if raw else default


def env_bool(name: str, default: bool = False) -> bool:
    raw = env(name).lower()
    return raw in {"1", "true", "yes"} if raw else default


@dataclass(frozen=True)
class CallConfig:
    """Everything that varies between benchmark runs."""

    audio_format: str
    language: str
    stt: str
    tts: str
    llm: str
    llm_model: str
    turn: str = "timeout"
    voice: str = ""  # TTS voice id; empty = SARVAM_TTS_VOICE or the per-language default
    agent: str = "realestate"
    lead: str = ""  # JSON of the website enquiry form (LEAD_FIELDS), realestate only

    @property
    def content_type(self) -> str:
        return AUDIO_FORMATS[self.audio_format][0]

    @property
    def sample_rate(self) -> int:
        return AUDIO_FORMATS[self.audio_format][1]

    @property
    def label(self) -> str:
        model = f":{self.llm_model}" if self.llm_model else ""
        return (
            f"{self.stt}|{self.tts}|{self.llm}{model}|{self.audio_format}|"
            f"{self.language}|turn={self.turn}|agent={self.agent}"
            + (f"|voice={self.voice}" if self.voice else "")
        )

    @property
    def lead_details(self) -> dict[str, str]:
        return parse_lead(self.lead)

    def validate(self) -> None:
        checks = [
            (self.audio_format, AUDIO_FORMATS, "AUDIO_FORMAT"),
            (self.language, LANGUAGES, "LANGUAGE"),
            (self.stt, STT_PROVIDERS, "STT_PROVIDER"),
            (self.tts, TTS_PROVIDERS, "TTS_PROVIDER"),
            (self.llm, LLM_PROVIDERS, "LLM_PROVIDER"),
            (self.turn, TURN_STRATEGIES, "TURN_STRATEGY"),
            (self.agent, AGENTS, "AGENT"),
        ]
        parse_lead(self.lead)  # raises ValueError on a malformed form payload
        if self.voice and not re.fullmatch(r"[a-z0-9_]{1,64}", self.voice):
            raise ValueError("voice must be a Sarvam speaker id (lowercase, digits, underscores)")
        for value, allowed, name in checks:
            if value not in allowed:
                raise ValueError(f"{name}={value!r} not in {sorted(allowed)}")
        required_keys = {
            "sarvam": "SARVAM_API_KEY",
            "deepgram": "DEEPGRAM_API_KEY",
            "cartesia": "CARTESIA_API_KEY",
            "elevenlabs": "ELEVENLABS_API_KEY",
            "openai": "OPENAI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
        }
        for provider in {self.stt, self.tts, self.llm}:
            key = required_keys[provider]
            if not env(key):
                raise ValueError(f"{provider} selected but {key} is empty in .env")
        if self.tts == "cartesia" and not env("CARTESIA_VOICE_ID"):
            raise ValueError("TTS_PROVIDER=cartesia needs CARTESIA_VOICE_ID (no default voice)")

    # --- transport through answer URL / websocket URL query params ---
    def encode(self) -> str:
        raw = json.dumps(asdict(self), separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, token: str) -> CallConfig:
        padded = token + "=" * (-len(token) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded))
        cfg = cls(**{k: str(v) for k, v in data.items()})
        cfg.validate()
        return cfg


def default_config() -> CallConfig:
    return CallConfig(
        audio_format=env("AUDIO_FORMAT", "mulaw8k"),
        language=env("LANGUAGE", "en"),
        stt=env("STT_PROVIDER", "sarvam"),
        tts=env("TTS_PROVIDER", "sarvam"),
        llm=env("LLM_PROVIDER", "anthropic"),
        llm_model=env("LLM_MODEL"),
        turn=env("TURN_STRATEGY", "timeout"),
        agent=env("AGENT", "realestate"),
    )


def with_overrides(base: CallConfig, **overrides: str | None) -> CallConfig:
    clean = {k: v for k, v in overrides.items() if v}
    cfg = replace(base, **clean)
    cfg.validate()
    return cfg


def clean_form_text(value: object, limit: int = 40) -> str:
    """Website form text is untrusted: keep letters (any script), digits, spaces and light
    punctuation, collapse whitespace, cap the length. It is later quoted to the LLM as data."""
    # Letters, combining marks (Telugu/Devanagari vowel signs) and digits in any script.
    text = "".join(
        ch if unicodedata.category(ch)[0] in "LMN" or ch in " .,&'/-" else " " for ch in str(value)
    )
    return re.sub(r"\s+", " ", text).strip()[:limit]


def parse_lead(raw: str) -> dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError("lead must be a JSON object") from e
    if not isinstance(data, dict):
        raise ValueError("lead must be a JSON object")
    lead = {k: clean_form_text(data.get(k, "")) for k in LEAD_FIELDS}
    if lead["bhk"] not in BHK_OPTIONS:
        raise ValueError(f"bhk must be one of {BHK_OPTIONS}")
    return {k: v for k, v in lead.items() if v}


def make_lead(**fields: str | None) -> str:
    """Form fields -> the CallConfig.lead JSON string (cleaned, empty fields dropped)."""
    lead = parse_lead(json.dumps({k: v or "" for k, v in fields.items() if k in LEAD_FIELDS}))
    return json.dumps(lead, ensure_ascii=False) if lead else ""


def normalize_in_number(raw: str) -> str:
    """Return an Indian number as Plivo expects it: digits only, with country code 91."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    if not (len(digits) == 12 and digits.startswith("91")):
        raise ValueError("expected an Indian number (10 digits, or 91 + 10 digits)")
    return digits


def mask(number: str) -> str:
    """Mask a phone number for logs: keep only the last 4 digits."""
    return "*" * max(len(number) - 4, 0) + number[-4:]


SPIKE_SECRET = env("SPIKE_SECRET")
SILENCE_TIMEOUT_S = env_float("SILENCE_TIMEOUT_S", 8.0)
MAX_CALL_S = env_float("MAX_CALL_S", 240.0)
VAD_STOP_SECS = env_float("VAD_STOP_SECS", 0.2)
TURN_SPEECH_TIMEOUT_S = env_float("TURN_SPEECH_TIMEOUT_S", 0.4)
L16_BIG_ENDIAN = env_bool("L16_BIG_ENDIAN", False)
RESULTS_DIR = env("RESULTS_DIR", "results")
