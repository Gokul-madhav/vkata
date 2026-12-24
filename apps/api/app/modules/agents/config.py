"""The agent configuration (master prompt section 5B). Stored as JSONB: `agents.draft_config`
(editable) and `agent_versions.config` (immutable snapshot).

A draft may be incomplete; `publish_problems` lists what must be filled before publishing.
Every free-text field has a length cap so a prompt can't grow without bound.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.agents.catalog import (
    DEFAULT_LLM,
    DEFAULT_STT,
    DEFAULT_TTS,
    LANGUAGES,
    LLM_MODELS,
    STT_MODELS,
    TTS_MODELS,
    TTS_VOICES,
    AmbientSound,
    AudioFormat,
    LanguageCode,
)

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Item = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def _default_languages() -> list[LanguageCode]:
    return ["en-IN"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderChoice(_Strict):
    provider: str
    model: str


class Objection(_Strict):
    objection: Item
    response: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class CallStep(_Strict):
    """One step of the call script: what the agent does, and when it moves on."""

    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    instructions: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    move_on_when: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


Choice = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
CaptureKind = Literal["text", "number", "yes_no", "choice", "date"]


class CaptureField(_Strict):
    """A detail the agent should find out during the call (e.g. budget, deadline)."""

    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    hint: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    kind: CaptureKind = "text"
    choices: list[Choice] = Field(default_factory=list, max_length=12)
    required: bool = False

    @model_validator(mode="after")
    def _choices(self) -> Self:
        if self.kind == "choice" and len(self.choices) < 2:
            raise ValueError(f"capture field {self.key!r}: a choice needs at least 2 options")
        if self.kind != "choice":
            self.choices = []
        return self


class Handoff(_Strict):
    enabled: bool = False
    rules: LongText = ""  # when to offer a human
    transfer_number: str | None = None  # E.164; the transfer itself comes with calls (Phase 6)

    @model_validator(mode="after")
    def _number(self) -> Self:
        if self.transfer_number == "":
            self.transfer_number = None
        if self.transfer_number is not None and not E164.match(self.transfer_number):
            raise ValueError("transfer_number must be in E.164 format, e.g. +919876543210")
        return self


class Providers(_Strict):
    stt: ProviderChoice = ProviderChoice(provider=DEFAULT_STT[0], model=DEFAULT_STT[1])
    llm: ProviderChoice = ProviderChoice(provider=DEFAULT_LLM[0], model=DEFAULT_LLM[1])
    tts: ProviderChoice = ProviderChoice(provider=DEFAULT_TTS[0], model=DEFAULT_TTS[1])

    @model_validator(mode="after")
    def _known(self) -> Self:
        for role, choice, table in (
            ("stt", self.stt, STT_MODELS),
            ("llm", self.llm, LLM_MODELS),
            ("tts", self.tts, TTS_MODELS),
        ):
            if choice.model not in table.get(choice.provider, {}):
                raise ValueError(f"unknown {role} provider/model: {choice.provider}/{choice.model}")
        return self


class AgentConfig(_Strict):
    description: ShortText = ""
    # Persona
    personality: LongText = ""
    communication_style: LongText = ""
    primary_objective: LongText = ""
    system_instructions: LongText = ""
    # Language and voice. The first language is the one the call starts in.
    languages: list[LanguageCode] = Field(default_factory=_default_languages, max_length=11)
    voices: dict[LanguageCode, str] = Field(default_factory=dict)
    speaking_speed: float = Field(default=1.0, ge=0.5, le=2.0)
    audio_format: AudioFormat = "mulaw_8k"
    # Background sound under the agent's voice, and how loud (0.05 = barely there, 1 = loud).
    ambient_sound: AmbientSound = "none"
    ambient_volume: float = Field(default=0.3, ge=0.05, le=1.0)
    # Conversation
    greeting: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    # Said instead of `greeting` when someone calls the agent's number (incoming calls).
    # Empty = a short "thanks for calling, how can I help?" in the first language.
    inbound_greeting: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    conversation_rules: list[Item] = Field(default_factory=list, max_length=30)
    business_info: LongText = ""
    objection_handling: list[Objection] = Field(default_factory=list, max_length=30)
    closing_instructions: LongText = ""
    # The call script, step by step (empty = free conversation towards the objective).
    call_flow: list[CallStep] = Field(default_factory=list, max_length=12)
    # Details to find out during the call.
    capture_fields: list[CaptureField] = Field(default_factory=list, max_length=20)
    end_call_conditions: list[Item] = Field(default_factory=list, max_length=20)
    handoff: Handoff = Field(default_factory=Handoff)
    # Limits
    max_call_duration_s: int = Field(default=300, ge=60, le=1800)
    silence_timeout_s: int = Field(default=8, ge=3, le=30)
    silence_reprompts: int = Field(default=1, ge=0, le=3)
    # Compliance: spoken as fixed audio before the conversation, never generated by the LLM.
    # Optional; empty recording line = calls are not recorded.
    ai_disclosure_line: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = (
        ""
    )
    recording_disclosure_line: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=500)
    ] = ""
    providers: Providers = Field(default_factory=Providers)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(set(self.languages)) != len(self.languages):
            raise ValueError("languages must not repeat")
        keys = [f.key for f in self.capture_fields]
        if len(set(keys)) != len(keys):
            raise ValueError("capture field keys must not repeat")
        voices = TTS_VOICES.get(self.providers.tts.model, {})
        for lang, voice in self.voices.items():
            if lang not in self.languages:
                raise ValueError(f"voice given for {lang}, which is not one of the languages")
            if voice not in voices.get(lang, []):
                raise ValueError(f"voice {voice!r} is not available for {lang}")
        return self


def publish_problems(name: str, config: AgentConfig) -> list[str]:
    """What stops a draft from being published (empty list = publishable)."""
    problems: list[str] = []
    if not name.strip():
        problems.append("Give the agent a name.")
    if not config.primary_objective:
        problems.append("Describe the agent's primary objective.")
    if not config.greeting:
        problems.append("Write the greeting the agent opens the call with.")
    if not config.languages:
        problems.append("Choose at least one language.")
    for lang in config.languages:
        if lang not in config.voices:
            problems.append(f"Choose a voice for {LANGUAGES[lang]}.")
    # Both disclosure lines are optional (owner's decision, 2026-12-01): without them the call
    # opens with the greeting. No recording line = the call is not recorded (processing.py).
    if config.handoff.enabled and not config.handoff.transfer_number:
        problems.append("Human handoff is on: add the number to transfer to.")
    return problems
