from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

from app.common.phones import InvalidPhone, normalize_in

Purpose = Literal["promotional", "service", "transactional"]
ConsentSource = Literal["web_form", "ivr", "paper", "verbal_recorded", "dlt", "import", "other"]
ContactStatus = Literal["active", "do_not_call", "erased"]
SuppressionReason = Literal["opt_out", "complaint", "manual", "erasure", "invalid"]


def _said(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Write where this person said yes, for example the form or the date.")
    return value


Evidence = Annotated[str, AfterValidator(_said)]  # the proof of a consent: never only spaces

TAG_RE = re.compile(r"^[\w][\w \-.:]{0,49}$", re.UNICODE)
FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
LANG_RE = re.compile(r"^[a-z]{2}-IN$")
MAX_FIELDS = 30
MAX_TAGS = 20


def clean_tags(tags: list[str]) -> list[str]:
    out: list[str] = []
    for raw in tags:
        tag = " ".join(raw.split()).lower()
        if not tag:
            continue
        if not TAG_RE.match(tag):
            raise ValueError(f"Tag {raw!r}: use letters, digits, spaces, - . : (max 50)")
        if tag not in out:
            out.append(tag)
    if len(out) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags per contact")
    return out


def clean_custom_fields(fields: dict[str, Any]) -> dict[str, Any]:
    if len(fields) > MAX_FIELDS:
        raise ValueError(f"At most {MAX_FIELDS} custom fields")
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if not FIELD_KEY_RE.match(key):
            raise ValueError(f"Field name {key!r}: lowercase letters, digits and _ (max 40)")
        if value is None:
            continue
        if not isinstance(value, str | int | float | bool):
            raise ValueError(f"Field {key!r}: only text, numbers and true/false")
        out[key] = value.strip()[:500] if isinstance(value, str) else value
    return out


def check_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError("Unknown time zone") from e
    return value


class ContactBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="", max_length=200)
    email: EmailStr | None = None
    language: str = Field(default="en-IN", pattern=LANG_RE.pattern)
    timezone: str = "Asia/Kolkata"
    tags: list[str] = Field(default_factory=list)
    custom_fields: dict[str, Any] = Field(default_factory=dict)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return clean_tags(v)

    @field_validator("custom_fields")
    @classmethod
    def _fields(cls, v: dict[str, Any]) -> dict[str, Any]:
        return clean_custom_fields(v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return check_timezone(v)


class ContactCreate(ContactBase):
    phone: str

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        try:
            return normalize_in(v)
        except InvalidPhone as e:
            raise ValueError(str(e)) from e


class ContactUpdate(BaseModel):
    """PATCH: only the fields sent change. The phone number cannot change (it is the identity
    consent and suppression hang on); create a new contact instead."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    language: str | None = Field(default=None, pattern=LANG_RE.pattern)
    timezone: str | None = None
    tags: list[str] | None = None
    custom_fields: dict[str, Any] | None = None
    status: Literal["active", "do_not_call"] | None = None

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else clean_tags(v)

    @field_validator("custom_fields")
    @classmethod
    def _fields(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if v is None else clean_custom_fields(v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return None if v is None else check_timezone(v)


class ConsentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    purpose: Purpose
    source: str
    captured_at: datetime
    expires_at: datetime
    evidence_ref: str
    dlt_registered: bool
    dlt_consent_ref: str | None
    revoked_at: datetime | None
    revoked_reason: str | None
    created_at: datetime
    valid: bool = False


class ConsentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Purpose
    source: ConsentSource
    captured_at: datetime | None = None  # default: now; never in the future
    evidence_ref: Evidence = Field(max_length=500)
    dlt_registered: bool = False
    dlt_consent_ref: str | None = Field(default=None, max_length=100)


class ConsentRevoke(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=200)


class ContactSummary(BaseModel):
    id: uuid.UUID
    phone_e164: str | None
    name: str
    status: ContactStatus
    tags: list[str]
    language: str
    suppressed: bool
    consent_purposes: list[Purpose]  # purposes with a valid consent right now
    created_at: datetime


class ContactOut(ContactSummary):
    email: str | None
    timezone: str
    custom_fields: dict[str, Any]
    source: str
    updated_at: datetime
    consents: list[ConsentOut]


class TagCount(BaseModel):
    tag: str
    count: int


class SuppressionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    phone_e164: str
    reason: SuppressionReason
    source: str
    note: str
    created_at: datetime


class PhoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        try:
            return normalize_in(v)
        except InvalidPhone as e:
            raise ValueError(str(e)) from e


class SuppressionCreate(PhoneIn):
    reason: Literal["opt_out", "complaint", "manual"] = "manual"
    note: str = Field(default="", max_length=500)


class SuppressionRemove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class EraseResult(BaseModel):
    found: bool  # False: nothing was held about this number; it is on the list now


class OptOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=500)


class OptOutResult(BaseModel):
    suppressed: bool
    consents_revoked: int
    calls_cancelled: int


class TimelineItem(BaseModel):
    at: datetime
    kind: Literal["audit", "consent", "call", "call_event"]
    title: str
    detail: dict[str, Any] = Field(default_factory=dict)
