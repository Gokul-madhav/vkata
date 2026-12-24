"""The agent a session runs, read from the api's runtime config (an immutable version, or a
draft for a browser test). Only the fields the pipeline needs; the api validated the rest."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

DEFAULT_STT = ("sarvam", "saaras:v4")
DEFAULT_LLM = ("anthropic", "claude-haiku-5-5")
DEFAULT_TTS = ("sarvam", "bulbul:v4-flash")


@dataclass(frozen=True)
class ProviderChoice:
    provider: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}"


@dataclass(frozen=True)
class AgentRuntime:
    organization_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version_id: uuid.UUID | None  # None: a draft in the browser test
    name: str
    system_prompt: str
    languages: tuple[str, ...]
    voices: dict[str, str]
    speaking_speed: float
    greeting: str
    ai_disclosure_line: str
    recording_disclosure_line: str
    max_call_duration_s: int
    silence_timeout_s: int
    silence_reprompts: int
    handoff_enabled: bool
    stt: ProviderChoice
    llm: ProviderChoice
    tts: ProviderChoice
    about_call: str = ""  # why this call happens; not part of the cached system prompt
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def language(self) -> str:
        return self.languages[0]

    @property
    def voice(self) -> str | None:
        return self.voices.get(self.language)

    @property
    def disclosures(self) -> str:
        parts = (self.ai_disclosure_line, self.recording_disclosure_line)
        return " ".join(p.strip() for p in parts if p and p.strip())


def _choice(raw: Any, default: tuple[str, str]) -> ProviderChoice:
    if isinstance(raw, dict) and raw.get("provider") and raw.get("model"):
        return ProviderChoice(str(raw["provider"]), str(raw["model"]))
    return ProviderChoice(*default)


def parse_agent(data: dict[str, Any]) -> AgentRuntime:
    """`data` is the api's AgentRuntimeConfig (or a test ticket's payload)."""
    cfg: dict[str, Any] = dict(data.get("config") or {})
    providers = cfg.get("providers") or {}
    handoff = cfg.get("handoff") or {}
    languages = tuple(str(x) for x in (cfg.get("languages") or ["en-IN"]))
    version = data.get("agent_version_id")
    return AgentRuntime(
        organization_id=uuid.UUID(str(data["organization_id"])),
        agent_id=uuid.UUID(str(data["agent_id"])),
        agent_version_id=uuid.UUID(str(version)) if version else None,
        name=str(data.get("name") or "Agent"),
        system_prompt=str(data.get("system_prompt") or ""),
        languages=languages or ("en-IN",),
        voices={str(k): str(v) for k, v in (cfg.get("voices") or {}).items()},
        speaking_speed=float(cfg.get("speaking_speed") or 1.0),
        greeting=str(cfg.get("greeting") or ""),
        ai_disclosure_line=str(cfg.get("ai_disclosure_line") or ""),
        recording_disclosure_line=str(cfg.get("recording_disclosure_line") or ""),
        max_call_duration_s=int(cfg.get("max_call_duration_s") or 300),
        silence_timeout_s=int(cfg.get("silence_timeout_s") or 8),
        silence_reprompts=int(cfg.get("silence_reprompts", 1)),
        handoff_enabled=bool(handoff.get("enabled") and handoff.get("transfer_number")),
        stt=_choice(providers.get("stt"), DEFAULT_STT),
        llm=_choice(providers.get("llm"), DEFAULT_LLM),
        tts=_choice(providers.get("tts"), DEFAULT_TTS),
        about_call=str(data.get("about_call") or ""),
        raw=cfg,
    )
