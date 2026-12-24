"""The compliance gate (compliance.md "Compliance gate", ADR 0007).

`is_callable(...)` is pure and deterministic: plain values in, a decision out. No database, no
clock, no network, no LLM. It returns **every** failing reason so the UI can list them all. It
runs at campaign start (preflight) and again immediately before every dial; there is no
override switch (compliance.md J1).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, time
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

Category = Literal["promotional", "service", "transactional"]
DndStatus = Literal["clear", "blocked", "unknown"]


class Reason(StrEnum):
    # organisation
    kyc_not_approved = "kyc_not_approved"
    a2p_not_declared = "a2p_not_declared"
    dlt_entity_missing = "dlt_entity_missing"
    # calling number
    number_missing = "number_missing"
    number_inactive = "number_inactive"
    number_not_in_a2p_declaration = "number_not_in_a2p_declaration"
    series_not_allowed = "series_not_allowed"
    series_requires_bfsi = "series_requires_bfsi"
    landline_commercial_disabled = "landline_commercial_disabled"
    dlt_header_not_approved = "dlt_header_not_approved"
    number_not_confirmed = "number_not_confirmed"
    # campaign
    content_category_missing = "content_category_missing"
    agent_deleted = "agent_deleted"
    # contact
    contact_not_active = "contact_not_active"
    suppressed = "suppressed"
    dnd_unverified = "dnd_unverified"
    dnd_blocked = "dnd_blocked"
    consent_missing = "consent_missing"
    consent_not_dlt_registered = "consent_not_dlt_registered"
    # time
    invalid_timezone = "invalid_timezone"
    outside_calling_window = "outside_calling_window"
    not_a_calling_day = "not_a_calling_day"


# What each reason means, for people (UI, preflight, contact timeline).
MESSAGES: dict[Reason, str] = {
    Reason.kyc_not_approved: "Business KYC is not approved yet.",
    Reason.a2p_not_declared: (
        "Automated (A2P) calling has not been declared to the telecom operator."
    ),
    Reason.dlt_entity_missing: "No DLT Principal Entity ID is set.",
    Reason.number_missing: "No calling number is selected.",
    Reason.number_inactive: "The calling number is not active.",
    Reason.number_not_in_a2p_declaration: "The calling number is not in the A2P declaration.",
    Reason.series_not_allowed: "This number series cannot make this category of call.",
    Reason.series_requires_bfsi: (
        "1600 numbers are only for banking, financial and insurance businesses."
    ),
    Reason.landline_commercial_disabled: "Landline numbers are switched off for business calls.",
    Reason.dlt_header_not_approved: "The calling number's DLT header is not approved.",
    Reason.number_not_confirmed: "The Vakta team has not confirmed yet that this number is yours.",
    Reason.content_category_missing: "Promotional campaigns need a TRAI content category.",
    Reason.agent_deleted: "The agent was deleted.",
    Reason.contact_not_active: "The contact is not active (deleted, do-not-call or erased).",
    Reason.suppressed: "The number is on the suppression list.",
    Reason.dnd_unverified: "The customer's DND preferences could not be checked.",
    Reason.dnd_blocked: "The customer has blocked this kind of call (DND).",
    Reason.consent_missing: "No valid consent for this call category.",
    Reason.consent_not_dlt_registered: "The consent is not registered on DLT.",
    Reason.invalid_timezone: "The contact's time zone is not valid.",
    Reason.outside_calling_window: "Outside the allowed calling hours.",
    Reason.not_a_calling_day: "Not a calling day for this campaign.",
}

# compliance.md section C: which categories each TRAI number series may carry.
SERIES_CATEGORIES: dict[str, frozenset[str]] = {
    "140": frozenset({"promotional"}),
    "1600": frozenset({"service", "transactional"}),  # BFSI and government only
    "1601": frozenset({"service", "transactional"}),  # other sectors, phased in
    "landline": frozenset({"service", "transactional"}),  # behind ALLOW_LANDLINE_COMMERCIAL
    "other": frozenset(),  # mobile or foreign CLIs never carry commercial calls
}
DLT_SERIES = frozenset({"140", "1600", "1601"})


@dataclass(frozen=True)
class Profile:
    kyc_status: str = "not_started"
    a2p_declaration_status: str = "not_declared"
    dlt_pe_id: str | None = None
    is_bfsi: bool = False
    calling_window_start: time | None = None
    calling_window_end: time | None = None


@dataclass(frozen=True)
class Number:
    series: str
    status: str = "active"
    a2p_declared: bool = False
    dlt_header_status: str = "pending"


@dataclass(frozen=True)
class Consent:
    purpose: str
    captured_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    dlt_registered: bool = False


@dataclass(frozen=True)
class Contact:
    status: str = "active"
    timezone: str = "Asia/Kolkata"
    suppressed: bool = False
    consents: Sequence[Consent] = ()
    dnd: DndStatus = "unknown"  # from the DndChecker; only consulted for promotional


@dataclass(frozen=True)
class Campaign:
    call_category: Category
    content_category: str | None = None
    window_start: time = time(0, 0)
    window_end: time = time(23, 59, 59)
    weekdays: Sequence[int] = (0, 1, 2, 3, 4, 5, 6)  # Monday = 0, in the contact's time zone
    agent_deleted: bool = False


@dataclass(frozen=True)
class Policy:
    """Platform settings (ApiSettings) the gate depends on."""

    window_start: time = time(9, 0)
    window_end: time = time(21, 0)
    allow_landline_commercial: bool = True
    require_dlt_consent_registration: bool = True
    # The platform window is also enforced in this zone: only +91 numbers are called, so a
    # contact's own time zone must not move the call outside Indian hours.
    window_timezone: str = "Asia/Kolkata"


@dataclass(frozen=True)
class GateResult:
    reasons: tuple[Reason, ...] = field(default_factory=tuple)

    @property
    def allowed(self) -> bool:
        return not self.reasons

    def messages(self) -> list[str]:
        return [MESSAGES[r] for r in self.reasons]


def is_callable(
    *,
    contact: Contact,
    campaign: Campaign,
    number: Number | None,
    profile: Profile | None,
    policy: Policy,
    now: datetime,
) -> GateResult:
    """Every reason this call may not be placed right now; empty means allowed."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    reasons: list[Reason] = []
    category = campaign.call_category
    reasons += _org_reasons(profile or Profile(), number)
    reasons += _number_reasons(number, profile or Profile(), category, policy)
    if category == "promotional" and not campaign.content_category:
        reasons.append(Reason.content_category_missing)
    if campaign.agent_deleted:
        reasons.append(Reason.agent_deleted)
    reasons += _contact_reasons(contact, category, policy, now)
    reasons += _time_reasons(contact, campaign, profile or Profile(), policy, now)
    return GateResult(tuple(dict.fromkeys(reasons)))  # de-duplicated, order kept


def _org_reasons(profile: Profile, number: Number | None) -> list[Reason]:
    reasons = []
    if profile.kyc_status != "approved":
        reasons.append(Reason.kyc_not_approved)
    if profile.a2p_declaration_status != "confirmed":
        reasons.append(Reason.a2p_not_declared)
    if number is not None and number.series in DLT_SERIES and not profile.dlt_pe_id:
        reasons.append(Reason.dlt_entity_missing)
    return reasons


def _number_reasons(
    number: Number | None, profile: Profile, category: str, policy: Policy
) -> list[Reason]:
    if number is None:
        return [Reason.number_missing]
    reasons = []
    if number.status != "active":
        reasons.append(Reason.number_inactive)
    if not number.a2p_declared:
        reasons.append(Reason.number_not_in_a2p_declaration)
    if category not in SERIES_CATEGORIES.get(number.series, frozenset()):
        reasons.append(Reason.series_not_allowed)
    if number.series == "1600" and not profile.is_bfsi:
        reasons.append(Reason.series_requires_bfsi)
    if number.series == "landline" and not policy.allow_landline_commercial:
        reasons.append(Reason.landline_commercial_disabled)
    if number.series in DLT_SERIES and number.dlt_header_status != "approved":
        reasons.append(Reason.dlt_header_not_approved)
    if number.series == "landline" and number.dlt_header_status in ("pending", "rejected"):
        reasons.append(Reason.number_not_confirmed)  # landlines have no header: see create_number
    return reasons


def _contact_reasons(
    contact: Contact, category: str, policy: Policy, now: datetime
) -> list[Reason]:
    reasons = []
    if contact.status != "active":
        reasons.append(Reason.contact_not_active)
    if contact.suppressed:
        reasons.append(Reason.suppressed)
    if category == "promotional":
        if contact.dnd == "blocked":
            reasons.append(Reason.dnd_blocked)
        elif contact.dnd != "clear":  # fail closed: unknown is not clear
            reasons.append(Reason.dnd_unverified)
    valid = [
        c
        for c in contact.consents
        if c.purpose == category and c.revoked_at is None and c.captured_at <= now < c.expires_at
    ]
    if not valid:
        reasons.append(Reason.consent_missing)
    elif (
        category == "promotional"
        and policy.require_dlt_consent_registration
        and not any(c.dlt_registered for c in valid)
    ):
        reasons.append(Reason.consent_not_dlt_registered)
    return reasons


def _time_reasons(
    contact: Contact, campaign: Campaign, profile: Profile, policy: Policy, now: datetime
) -> list[Reason]:
    try:
        local = now.astimezone(ZoneInfo(contact.timezone))
    except (ZoneInfoNotFoundError, ValueError):
        return [Reason.invalid_timezone]
    reasons = []
    if local.weekday() not in campaign.weekdays:
        reasons.append(Reason.not_a_calling_day)
    start, end = effective_window(campaign, profile, policy)
    platform = now.astimezone(ZoneInfo(policy.window_timezone)).time().replace(tzinfo=None)
    if not (start <= local.time().replace(tzinfo=None) < end) or not (
        policy.window_start <= platform < policy.window_end
    ):
        reasons.append(Reason.outside_calling_window)
    return reasons


def effective_window(campaign: Campaign, profile: Profile, policy: Policy) -> tuple[time, time]:
    """The intersection of the platform, org and campaign windows (each can only narrow).
    An empty intersection (start >= end) means no time is allowed."""
    starts = [policy.window_start, campaign.window_start]
    ends = [policy.window_end, campaign.window_end]
    if profile.calling_window_start and profile.calling_window_end:
        starts.append(profile.calling_window_start)
        ends.append(profile.calling_window_end)
    return max(starts), min(ends)
