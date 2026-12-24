from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.agents.catalog import LanguageCode
from app.modules.agents.schemas import AgentOut, ChatMessage
from app.modules.appointments.service import DayHours

Brief = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text300 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Text1000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Item120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Item200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
UiLanguage = Literal["en", "te", "hi"]
Mode = Literal["bulk", "instant", "inbound"]


class BriefIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    brief: Brief
    language: LanguageCode = "en-IN"  # the language the call starts in
    natural_spoken: bool = True  # casual, code-mixed speech (Telugu/Hindi with English words)
    mode: Mode = "bulk"
    ui_language: UiLanguage = "en"  # language of the options shown to the user


class QuestionsOut(BaseModel):
    """Options for the five quick questions, tailored to the brief."""

    agent_name: str
    role: str
    business_placeholder: str
    next_step_options: list[str]
    collect_options: list[str]
    objection: str
    objection_options: list[str]
    never_say_options: list[str]


class BuildAnswers(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business: Text1000 = ""
    next_step: Text300 = ""
    collect: list[Item120] = Field(default_factory=list, max_length=20)
    collect_more: Text500 = ""
    objection: Text200 = ""
    objection_response: Text300 = ""
    never_say: list[Item200] = Field(default_factory=list, max_length=20)
    never_say_more: Text1000 = ""


class BuildIn(BriefIn):
    answers: BuildAnswers = Field(default_factory=BuildAnswers)


class AssistIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Message
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    ui_language: UiLanguage = "en"


class Proposal(BaseModel):
    """A change the assistant suggests. Nothing is saved until the user applies it with
    PATCH /agents/{id} (`name` + `config`, `expected_revision` = `base_revision`)."""

    name: str | None
    config: dict[str, Any]
    changed: list[str]
    before: dict[str, Any]
    base_revision: int


class AssistOut(BaseModel):
    reply: str
    proposal: Proposal | None


class BuildOut(BaseModel):
    agent: AgentOut
    model: str
    # The booking calendar had no hours of its own yet: it now has the ones from the brief.
    calendar_hours: list[DayHours] | None = None
