from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.compliance.dnd import CONTENT_CATEGORIES
from app.modules.contacts.schemas import check_timezone, clean_tags

Category = Literal["promotional", "service", "transactional"]
Status = Literal["draft", "scheduled", "running", "paused", "stopping", "stopped", "completed"]
RetryOutcome = Literal["no_answer", "busy", "failed"]
DEFAULT_RETRY_ON: tuple[RetryOutcome, ...] = ("no_answer", "busy")


class Audience(BaseModel):
    """Who is called: every active contact, or those with any of these tags."""

    model_config = ConfigDict(extra="forbid")

    all: bool = False
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return clean_tags(v)

    @model_validator(mode="after")
    def _some(self) -> Audience:
        if not self.all and not self.tags:
            raise ValueError("Choose all contacts or at least one tag")
        if self.all:
            self.tags = []
        return self


class CampaignFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    agent_id: uuid.UUID
    phone_number_id: uuid.UUID | None = None
    call_category: Category
    content_category: str | None = None
    audience: Audience
    timezone: str = "Asia/Kolkata"
    window_start: time = time(10, 0)
    window_end: time = time(19, 0)
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5])
    max_concurrent: int = Field(default=2, ge=1, le=100)
    max_attempts: int = Field(default=2, ge=1, le=5)
    retry_interval_min: int = Field(default=60, ge=5, le=10080)
    retry_on: list[RetryOutcome] = Field(default_factory=lambda: list(DEFAULT_RETRY_ON))
    priority: int = Field(default=0, ge=0, le=10)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return check_timezone(v)

    @field_validator("weekdays")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        days = sorted(set(v))
        if not days or any(d < 0 or d > 6 for d in days):
            raise ValueError("Pick at least one weekday (0 = Monday ... 6 = Sunday)")
        return days

    @field_validator("retry_on")
    @classmethod
    def _retry(cls, v: list[RetryOutcome]) -> list[RetryOutcome]:
        return sorted(set(v))

    @model_validator(mode="after")
    def _consistent(self) -> CampaignFields:
        if self.window_start >= self.window_end:
            raise ValueError("The calling window must start before it ends")
        if self.content_category is not None and self.content_category not in CONTENT_CATEGORIES:
            raise ValueError("Unknown content category")
        if self.call_category != "promotional":
            self.content_category = None
        return self


class CampaignCreate(CampaignFields):
    pass


class CampaignUpdate(BaseModel):
    """PATCH. In draft every field can change; once launched only name, description, priority
    and max_concurrent can (the rest was the basis of the compliance check)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    agent_id: uuid.UUID | None = None
    refresh_agent_version: bool = False  # re-pin to the agent's latest published version
    phone_number_id: uuid.UUID | None = None
    call_category: Category | None = None
    content_category: str | None = None
    audience: Audience | None = None
    timezone: str | None = None
    window_start: time | None = None
    window_end: time | None = None
    weekdays: list[int] | None = None
    max_concurrent: int | None = Field(default=None, ge=1, le=100)
    max_attempts: int | None = Field(default=None, ge=1, le=5)
    retry_interval_min: int | None = Field(default=None, ge=5, le=10080)
    retry_on: list[RetryOutcome] | None = None
    priority: int | None = Field(default=None, ge=0, le=10)


LIVE_EDITABLE = frozenset({"name", "description", "priority", "max_concurrent"})


class ReasonOut(BaseModel):
    code: str
    message: str


class Progress(BaseModel):
    total: int = 0
    queued: int = 0
    active: int = 0
    done: int = 0
    blocked: int = 0
    cancelled: int = 0
    outcomes: dict[str, int] = Field(default_factory=dict)  # calls by final status
    calls_in_flight: int = 0


class CampaignSummary(BaseModel):
    id: uuid.UUID
    name: str
    status: Status
    call_category: Category
    agent_id: uuid.UUID
    agent_name: str
    agent_version_no: int | None
    priority: int
    progress: Progress
    start_at: datetime | None
    launched_at: datetime | None
    created_at: datetime


class Waiting(BaseModel):
    """People who wait for the same reason: outside calling hours, a second try later, called
    minutes ago, on another call, all lines busy, no credits, or simply next."""

    why: Literal["hours", "retry", "recent", "on_call", "lines", "credits", "next"]
    people: int
    at: datetime | None  # the first of them can be called from here, when known


Result = Literal[
    "opted_out",
    "booked",
    "interested",
    "callback",
    "not_interested",
    "talked",
    "silent",
    "not_reached",
    "skipped",
    "waiting",
]


class Overview(BaseModel):
    """What came of the people of a campaign, every person once."""

    reached: int
    counts: dict[Result, int]


class CampaignOut(CampaignSummary):
    results: Overview | None = None  # as below; from the same moment as `progress`
    waiting: list[Waiting] = Field(default_factory=list)  # filled when one campaign is opened
    description: str
    agent_version_id: uuid.UUID
    phone_number_id: uuid.UUID | None
    phone_number: str | None
    content_category: str | None
    audience: Audience
    timezone: str
    window_start: time
    window_end: time
    weekdays: list[int]
    max_concurrent: int
    max_attempts: int
    retry_interval_min: int
    retry_on: list[str]
    stopped_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime


class ScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_at: datetime

    @field_validator("start_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("start_at needs a time zone")
        return v


class StopRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=200)


class Preflight(BaseModel):
    ready: bool  # campaign-level checks pass (start would be accepted)
    campaign_reasons: list[ReasonOut]
    audience_total: int
    audience_checked: int
    callable_now: int
    blocked: dict[str, int]  # reason code -> number of contacts
    temporary: list[str]  # reason codes that clear by themselves (time of day/week)
    window: dict[str, str]  # effective window, HH:MM
    # What starting it means, for the question before the start.
    will_call: int  # people, whatever the time is now ("up to": the rest is not checked here)
    called_last_day: int  # of those checked, rung by this business in the last 24 hours
    credits_left: float
    credits_max: float  # everybody answers and talks for as long as the agent may
    credits_usual: float | None  # going by this agent's own calls; None = too few calls yet


class LaunchResult(BaseModel):
    campaign: CampaignOut
    jobs_created: int
