from __future__ import annotations

import uuid
import zoneinfo
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

OrgName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


def _valid_tz(value: str) -> str:
    if value not in zoneinfo.available_timezones():
        raise ValueError("Unknown time zone")
    return value


TimeZone = Annotated[str, AfterValidator(_valid_tz)]


class OrgCreate(BaseModel):
    name: OrgName
    timezone: TimeZone = "Asia/Kolkata"


class OrgUpdate(BaseModel):
    name: OrgName | None = None
    timezone: TimeZone | None = None


class OrgOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    recording_retention_days: int = Field(description="Days recordings are kept")
    transcript_retention_days: int
    created_at: datetime
