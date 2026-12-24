"""Request/response shapes of /api/v1/agents/{id}/instant and the public intake."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SourceMode = Literal["undecided", "page", "own_site"]
AfterHours = Literal["call_later", "hold", "skip"]
Category = Literal["service", "transactional", "promotional"]
LeadStatus = Literal["scheduled", "held", "skipped", "waiting", "duplicate"]


class Reason(BaseModel):
    code: str
    message: str


class MediaOut(BaseModel):
    logo: str | None = None
    photos: list[str] = []


class SetupOut(BaseModel):
    agent_id: uuid.UUID
    live: bool
    source_mode: SourceMode
    call_category: Category
    delay_s: int
    after_hours: AfterHours
    window_start: str
    window_end: str
    weekdays: list[int]
    max_attempts: int
    retry_interval_min: int
    phone_number_id: uuid.UUID | None
    campaign_id: uuid.UUID | None
    business_name: str
    consent_text: str
    page: dict[str, Any] | None
    page_built_at: datetime | None
    page_credits: int
    media: MediaOut
    # Pictures are served at {page_path}/img/{id} (a path on the api).
    page_path: str
    # Public addresses (built from PUBLIC_API_URL, else the request's own host).
    page_url: str
    intake_url: str
    intake_key: str
    # Why it can't go live right now (empty = it can).
    blockers: list[Reason]
    agent_published: bool


class SetupUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_mode: SourceMode | None = None
    # call_category is not editable: leads give "service" consent on a web form. Promotional
    # calls need DLT-registered consent, and transactional consent lasts only minutes.
    delay_s: int | None = Field(default=None, ge=0, le=86400)
    after_hours: AfterHours | None = None
    window_start: time | None = None
    window_end: time | None = None
    weekdays: list[int] | None = Field(default=None, min_length=1, max_length=7)
    max_attempts: int | None = Field(default=None, ge=1, le=5)
    retry_interval_min: int | None = Field(default=None, ge=5, le=1440)
    phone_number_id: uuid.UUID | None = None
    business_name: str | None = Field(default=None, min_length=1, max_length=80)
    consent_text: str | None = Field(default=None, min_length=20, max_length=400)
    page: dict[str, Any] | None = None

    @field_validator("weekdays")
    @classmethod
    def _days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("weekdays are 0 (Monday) to 6 (Sunday)")
        return sorted(set(v))


class LiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    live: bool


class PageBriefIn(BaseModel):
    """What the owner tells us before the page is written."""

    model_config = ConfigDict(extra="forbid")
    business_name: str = Field(default="", max_length=80)
    what_you_do: str = Field(default="", max_length=800)
    customers: str = Field(default="", max_length=400)
    location: str = Field(default="", max_length=120)
    strengths: str = Field(default="", max_length=800)
    offers: str = Field(default="", max_length=500)
    style: Literal["fresh", "bold", "elegant", "warm", "minimal"] = "fresh"
    accent: Literal[
        "auto", "violet", "teal", "blue", "green", "orange", "rose", "slate", "gold"
    ] = "auto"
    form_fields: list[Literal["email", "city", "best_time", "service", "budget", "message"]] = (
        Field(default_factory=list, max_length=6)
    )
    ask_question: bool = True


class BuildPageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notes: str = Field(default="", max_length=1500)
    brief: PageBriefIn | None = None


class EditPageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: str = Field(min_length=3, max_length=1500)


class TestLeadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="", max_length=120)
    phone: str = Field(max_length=32)  # normalize_in says what is wrong with it
    consent: bool


class LeadOut(BaseModel):
    id: uuid.UUID
    source: str
    name: str
    phone_e164: str | None
    fields: dict[str, Any]
    status: LeadStatus
    reason: str
    call_at: datetime | None
    call_id: uuid.UUID | None
    call_status: str | None
    contact_id: uuid.UUID | None
    created_at: datetime


class LeadAccepted(BaseModel):
    ok: bool = True
    status: LeadStatus
