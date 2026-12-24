from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.agents.config import AgentConfig
from app.modules.appointments.stated_hours import HoursDifference

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    config: AgentConfig = Field(default_factory=AgentConfig)


class AgentUpdate(BaseModel):
    """Partial update. `config` holds only the top-level config fields being changed."""

    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    config: dict[str, Any] | None = None
    expected_revision: int | None = None  # 409 if the draft changed since you loaded it


class VersionSummary(BaseModel):
    id: uuid.UUID
    version_no: int
    name: str
    languages: list[str]
    llm_model: str
    prompt_template_version: str
    note: str | None
    published_at: datetime
    published_by: uuid.UUID | None


class AgentVersionOut(VersionSummary):
    agent_id: uuid.UUID
    config: AgentConfig
    system_prompt: str
    stt_provider: str
    stt_model: str
    llm_provider: str
    tts_provider: str
    tts_model: str


class AgentSummary(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    languages: list[str]
    status: Literal["draft", "published"]
    has_unpublished_changes: bool
    current_version_no: int | None
    created_at: datetime
    updated_at: datetime


class AgentOut(AgentSummary):
    config: AgentConfig
    draft_revision: int
    current_version: VersionSummary | None
    publish_problems: list[str]
    # The agent says other opening hours than the calendar it books in. Does not stop publishing.
    hours_differ: list[HoursDifference] = []


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class PromptPreview(BaseModel):
    system_prompt: str
    prompt_template_version: str


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class TestChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: uuid.UUID | None = None  # None = the current draft
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)


class RetrievedChunkOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    seq: int
    content: str
    score: float
    used: bool  # passed the relevance threshold and was given to the model


class TestChatUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int


class TestChatResponse(BaseModel):
    reply: str
    stop_reason: str | None
    model: str
    prompt_template_version: str
    version_no: int | None  # None = draft
    retrieved: list[RetrievedChunkOut]
    retrieval_error: str | None
    usage: TestChatUsage
    credits: float = 0  # what this reply cost the org
    latency_ms: int
