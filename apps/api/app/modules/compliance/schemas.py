from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

KycStatus = Literal["not_started", "submitted", "approved", "rejected"]
A2PStatus = Literal["not_declared", "confirmed"]
HeaderStatus = Literal["not_required", "pending", "approved", "rejected"]


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kyc_status: KycStatus = "not_started"
    kyc_document_type: str | None = None
    kyc_reference: str | None = None
    kyc_reject_reason: str | None = None
    a2p_declaration_status: A2PStatus = "not_declared"
    a2p_declared_at: date | None = None
    a2p_declaration_ref: str | None = None
    dlt_pe_id: str | None = None
    dlt_tm_id: str | None = None
    is_bfsi: bool = False
    bfsi_regulator: str | None = None
    calling_window_start: time | None = None
    calling_window_end: time | None = None
    updated_at: datetime | None = None


class ProfileUpdate(BaseModel):
    """PUT: the whole profile. Org admins self-attest here; platform verification comes later."""

    model_config = ConfigDict(extra="forbid")

    kyc_status: KycStatus
    kyc_document_type: Literal["gst", "cin", "udyam"] | None = None
    kyc_reference: str | None = Field(default=None, max_length=100)
    a2p_declaration_status: A2PStatus
    a2p_declared_at: date | None = None
    a2p_declaration_ref: str | None = Field(default=None, max_length=200)
    dlt_pe_id: str | None = Field(default=None, max_length=40, pattern=r"^[0-9A-Za-z]+$")
    dlt_tm_id: str | None = Field(default=None, max_length=40, pattern=r"^[0-9A-Za-z]+$")
    is_bfsi: bool = False
    bfsi_regulator: Literal["rbi", "irdai", "sebi", "pfrda"] | None = None
    calling_window_start: time | None = None
    calling_window_end: time | None = None

    @model_validator(mode="after")
    def _consistent(self) -> ProfileUpdate:
        if self.a2p_declaration_status == "confirmed" and self.a2p_declared_at is None:
            raise ValueError("Give the date the A2P declaration was made")
        if self.is_bfsi and self.bfsi_regulator is None:
            raise ValueError("Choose the BFSI regulator")
        if (self.calling_window_start is None) != (self.calling_window_end is None):
            raise ValueError("Set both ends of the calling window, or neither")
        if (
            self.calling_window_start
            and self.calling_window_end
            and self.calling_window_start >= self.calling_window_end
        ):
            raise ValueError("The calling window must start before it ends")
        return self


class NumberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    e164: str
    label: str
    provider: str
    series: str
    allowed_categories: list[str]
    dlt_header_status: HeaderStatus
    reject_reason: str | None = None
    a2p_declared: bool
    status: Literal["active", "inactive"]
    created_at: datetime


class NumberCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str = Field(min_length=3, max_length=32)
    label: str = Field(default="", max_length=80)
    a2p_declared: bool = False
    dlt_header_status: HeaderStatus | None = None


class NumberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=80)
    a2p_declared: bool | None = None
    dlt_header_status: HeaderStatus | None = None
    status: Literal["active", "inactive"] | None = None


class ContentCategory(BaseModel):
    key: str
    code: int
    label: str
