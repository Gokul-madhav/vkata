"""The compliance gate matrix (Phase 4 required test). Pure unit tests: no database.

Each test starts from a call that is allowed, changes one input, and checks that exactly the
expected reason appears; the gate must report every failing reason at once."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.modules.compliance.gate import (
    MESSAGES,
    Campaign,
    Consent,
    Contact,
    GateResult,
    Number,
    Policy,
    Profile,
    Reason,
    effective_window,
    is_callable,
)

# Tuesday 1 Dec 2026, 10:00 in India (04:30 UTC).
NOW = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)
PROFILE = Profile(kyc_status="approved", a2p_declaration_status="confirmed", dlt_pe_id="1101")
POLICY = Policy()
NUMBERS = {
    "promotional": Number(series="140", a2p_declared=True, dlt_header_status="approved"),
    "service": Number(series="1601", a2p_declared=True, dlt_header_status="approved"),
    "transactional": Number(series="1601", a2p_declared=True, dlt_header_status="approved"),
}


def consent(purpose: str, **kw: object) -> Consent:
    base = Consent(
        purpose=purpose,
        captured_at=NOW - timedelta(days=1),
        expires_at=NOW + timedelta(days=1),
        dlt_registered=True,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def contact(category: str, **kw: object) -> Contact:
    base = Contact(consents=(consent(category),), dnd="clear")
    return replace(base, **kw)  # type: ignore[arg-type]


def campaign(category: str, **kw: object) -> Campaign:
    base = Campaign(
        call_category=category,  # type: ignore[arg-type]
        content_category="real_estate" if category == "promotional" else None,
        window_start=time(9, 0),
        window_end=time(20, 0),
    )
    return replace(base, **kw)  # type: ignore[arg-type]


def check(category: str = "service", **over: object) -> GateResult:
    args: dict[str, object] = {
        "contact": contact(category),
        "campaign": campaign(category),
        "number": NUMBERS[category],
        "profile": PROFILE,
        "policy": POLICY,
        "now": NOW,
    }
    args.update(over)
    return is_callable(**args)  # type: ignore[arg-type]


def test_now_is_a_tuesday_morning_in_india() -> None:
    local = NOW.astimezone(ZoneInfo("Asia/Kolkata"))
    assert (local.weekday(), local.hour, local.minute) == (1, 10, 0)


@pytest.mark.parametrize("category", ["promotional", "service", "transactional"])
def test_baseline_is_allowed(category: str) -> None:
    result = check(category)
    assert result.allowed, result.reasons
    assert result.messages() == []


# ---------- organisation ----------


@pytest.mark.parametrize("kyc", ["not_started", "submitted", "rejected"])
def test_kyc_must_be_approved(kyc: str) -> None:
    assert check(profile=replace(PROFILE, kyc_status=kyc)).reasons == (Reason.kyc_not_approved,)


def test_a2p_declaration_must_be_confirmed() -> None:
    result = check(profile=replace(PROFILE, a2p_declaration_status="not_declared"))
    assert result.reasons == (Reason.a2p_not_declared,)


def test_missing_profile_fails_closed() -> None:
    result = check(profile=None)
    assert Reason.kyc_not_approved in result.reasons
    assert Reason.a2p_not_declared in result.reasons
    assert Reason.dlt_entity_missing in result.reasons


def test_dlt_series_needs_a_principal_entity() -> None:
    result = check(profile=replace(PROFILE, dlt_pe_id=None))
    assert result.reasons == (Reason.dlt_entity_missing,)


def test_landline_does_not_need_dlt() -> None:
    number = Number(series="landline", a2p_declared=True, dlt_header_status="not_required")
    assert check(profile=replace(PROFILE, dlt_pe_id=None), number=number).allowed


# ---------- calling number ----------


def test_number_is_required() -> None:
    assert check(number=None).reasons == (Reason.number_missing,)


def test_number_must_be_active() -> None:
    number = replace(NUMBERS["service"], status="inactive")
    assert check(number=number).reasons == (Reason.number_inactive,)


def test_number_must_be_in_the_a2p_declaration() -> None:
    number = replace(NUMBERS["service"], a2p_declared=False)
    assert check(number=number).reasons == (Reason.number_not_in_a2p_declaration,)


@pytest.mark.parametrize("header", ["pending", "rejected"])
def test_dlt_header_must_be_approved(header: str) -> None:
    number = replace(NUMBERS["service"], dlt_header_status=header)
    assert check(number=number).reasons == (Reason.dlt_header_not_approved,)


# Series x category: True = the series may carry the category (compliance.md section C).
SERIES_MATRIX = [
    ("140", "promotional", True),
    ("140", "service", False),
    ("140", "transactional", False),
    ("1600", "promotional", False),
    ("1600", "service", True),
    ("1600", "transactional", True),
    ("1601", "promotional", False),
    ("1601", "service", True),
    ("1601", "transactional", True),
    ("landline", "promotional", False),
    ("landline", "service", True),
    ("landline", "transactional", True),
    ("other", "promotional", False),
    ("other", "service", False),
    ("other", "transactional", False),
]


@pytest.mark.parametrize(("series", "category", "allowed"), SERIES_MATRIX)
def test_series_category_matrix(series: str, category: str, allowed: bool) -> None:
    number = Number(
        series=series,
        a2p_declared=True,
        dlt_header_status="approved" if series in ("140", "1600", "1601") else "not_required",
    )
    profile = replace(PROFILE, is_bfsi=True)  # isolate the series rule from the BFSI rule
    result = check(category, number=number, profile=profile)
    assert (Reason.series_not_allowed not in result.reasons) is allowed
    assert result.allowed is allowed


def test_1600_is_only_for_bfsi() -> None:
    number = Number(series="1600", a2p_declared=True, dlt_header_status="approved")
    assert check(number=number).reasons == (Reason.series_requires_bfsi,)
    assert check(number=number, profile=replace(PROFILE, is_bfsi=True)).allowed


def test_landline_waits_until_the_platform_confirms_it() -> None:
    for status in ("pending", "rejected"):
        number = Number(series="landline", a2p_declared=True, dlt_header_status=status)
        assert check(number=number).reasons == (Reason.number_not_confirmed,)


def test_landline_switch_blocks_landlines() -> None:
    number = Number(series="landline", a2p_declared=True, dlt_header_status="not_required")
    policy = replace(POLICY, allow_landline_commercial=False)
    assert check(number=number, policy=policy).reasons == (Reason.landline_commercial_disabled,)


def test_promotional_from_landline_is_never_allowed_even_with_the_switch_on() -> None:
    number = Number(series="landline", a2p_declared=True, dlt_header_status="not_required")
    assert Reason.series_not_allowed in check("promotional", number=number).reasons


# ---------- campaign ----------


def test_promotional_needs_a_content_category() -> None:
    result = check("promotional", campaign=campaign("promotional", content_category=None))
    assert result.reasons == (Reason.content_category_missing,)


# ---------- contact ----------


@pytest.mark.parametrize("status", ["do_not_call", "erased"])
def test_contact_must_be_active(status: str) -> None:
    result = check(contact=contact("service", status=status))
    assert result.reasons == (Reason.contact_not_active,)


def test_suppressed_numbers_are_never_called() -> None:
    for category in ("promotional", "service", "transactional"):
        result = check(category, contact=contact(category, suppressed=True))
        assert result.reasons == (Reason.suppressed,)


def test_promotional_dnd_unknown_fails_closed() -> None:
    result = check("promotional", contact=contact("promotional", dnd="unknown"))
    assert result.reasons == (Reason.dnd_unverified,)


def test_promotional_dnd_blocked() -> None:
    result = check("promotional", contact=contact("promotional", dnd="blocked"))
    assert result.reasons == (Reason.dnd_blocked,)


@pytest.mark.parametrize("category", ["service", "transactional"])
def test_dnd_does_not_apply_to_service_or_transactional(category: str) -> None:
    # Schedule-II: customers cannot block service or transactional calls.
    assert check(category, contact=contact(category, dnd="unknown")).allowed
    assert check(category, contact=contact(category, dnd="blocked")).allowed


def test_consent_is_required() -> None:
    assert check(contact=contact("service", consents=())).reasons == (Reason.consent_missing,)


def test_consent_for_another_purpose_does_not_count() -> None:
    result = check(contact=contact("service", consents=(consent("promotional"),)))
    assert result.reasons == (Reason.consent_missing,)


def test_expired_consent_does_not_count() -> None:
    old = consent("service", captured_at=NOW - timedelta(days=8), expires_at=NOW)
    assert check(contact=contact("service", consents=(old,))).reasons == (Reason.consent_missing,)


def test_future_consent_does_not_count() -> None:
    later = consent("service", captured_at=NOW + timedelta(minutes=1))
    result = check(contact=contact("service", consents=(later,)))
    assert result.reasons == (Reason.consent_missing,)


def test_revoked_consent_does_not_count() -> None:
    gone = consent("service", revoked_at=NOW - timedelta(hours=1))
    assert check(contact=contact("service", consents=(gone,))).reasons == (Reason.consent_missing,)


def test_one_valid_consent_among_invalid_ones_is_enough() -> None:
    consents = (consent("service", revoked_at=NOW), consent("service"))
    assert check(contact=contact("service", consents=consents)).allowed


def test_promotional_consent_must_be_dlt_registered() -> None:
    unregistered = consent("promotional", dlt_registered=False)
    result = check("promotional", contact=contact("promotional", consents=(unregistered,)))
    assert result.reasons == (Reason.consent_not_dlt_registered,)


def test_dlt_registration_switch() -> None:
    unregistered = consent("promotional", dlt_registered=False)
    policy = replace(POLICY, require_dlt_consent_registration=False)
    result = check(
        "promotional", contact=contact("promotional", consents=(unregistered,)), policy=policy
    )
    assert result.allowed


def test_service_consent_need_not_be_dlt_registered() -> None:
    unregistered = consent("service", dlt_registered=False)
    assert check(contact=contact("service", consents=(unregistered,))).allowed


# ---------- time ----------


@pytest.mark.parametrize(
    ("utc_hour", "utc_minute", "allowed"),
    [
        (3, 29, False),  # 08:59 IST, before the campaign window opens
        (3, 30, True),  # 09:00 IST, opens (inclusive)
        (14, 29, True),  # 19:59 IST
        (14, 30, False),  # 20:00 IST, closes (exclusive)
        (20, 0, False),  # 01:30 IST next day
    ],
)
def test_calling_window_edges(utc_hour: int, utc_minute: int, allowed: bool) -> None:
    now = NOW.replace(hour=utc_hour, minute=utc_minute)
    result = check(now=now)
    assert (Reason.outside_calling_window not in result.reasons) is allowed


def test_window_is_in_the_contacts_time_zone() -> None:
    # 10:00 in India is 04:30 UTC: a contact recorded in UTC is outside a 09:00-20:00 window.
    result = check(contact=contact("service", timezone="UTC"))
    assert result.reasons == (Reason.outside_calling_window,)


def test_platform_window_also_holds_in_india_whatever_the_contacts_zone() -> None:
    # Audit C2: 23:00 IST is 09:30 in Los Angeles. Only +91 numbers are called, so the person
    # is in India: the platform's 09:00-21:00 must hold in IST too.
    late_ist = datetime(2026, 12, 1, 17, 30, tzinfo=UTC)  # 23:00 IST, 09:30 PST
    la = contact("service", timezone="America/Los_Angeles")
    wide = campaign("service", window_start=time(0, 0), window_end=time(23, 59))
    result = check(contact=la, campaign=wide, now=late_ist)
    assert result.reasons == (Reason.outside_calling_window,)
    # Inside both: 20:00 IST is 06:30 PST, outside LA's window: still blocked (only narrows).
    assert (
        Reason.outside_calling_window
        in check(contact=la, campaign=wide, now=datetime(2026, 12, 1, 14, 30, tzinfo=UTC)).reasons
    )


def test_invalid_time_zone_fails_closed() -> None:
    result = check(contact=contact("service", timezone="Mars/Olympus"))
    assert result.reasons == (Reason.invalid_timezone,)


def test_platform_window_caps_a_wider_campaign_window() -> None:
    wide = campaign("service", window_start=time(6, 0), window_end=time(23, 0))
    early = NOW.replace(hour=2, minute=0)  # 07:30 IST: inside the campaign, outside platform
    assert check(campaign=wide, now=early).reasons == (Reason.outside_calling_window,)


def test_org_window_narrows_further() -> None:
    profile = replace(PROFILE, calling_window_start=time(11, 0), calling_window_end=time(17, 0))
    assert check(profile=profile).reasons == (Reason.outside_calling_window,)  # 10:00 IST


def test_disjoint_windows_allow_nothing() -> None:
    profile = replace(PROFILE, calling_window_start=time(18, 0), calling_window_end=time(19, 0))
    late = campaign("service", window_start=time(9, 0), window_end=time(12, 0))
    start, end = effective_window(late, profile, POLICY)
    assert start >= end
    assert Reason.outside_calling_window in check(profile=profile, campaign=late).reasons


def test_weekdays_are_checked_in_the_contacts_time_zone() -> None:
    weekend_only = campaign("service", weekdays=(5, 6))
    assert check(campaign=weekend_only).reasons == (Reason.not_a_calling_day,)


def test_naive_now_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        check(now=NOW.replace(tzinfo=None))


# ---------- all reasons at once ----------


def test_every_failing_reason_is_reported() -> None:
    result = check(
        "promotional",
        profile=None,
        number=Number(series="landline"),
        campaign=campaign("promotional", content_category=None, weekdays=(6,)),
        contact=Contact(status="do_not_call", suppressed=True, consents=(), dnd="unknown"),
        now=NOW.replace(hour=18),
    )
    assert set(result.reasons) == {
        Reason.kyc_not_approved,
        Reason.a2p_not_declared,
        Reason.number_not_in_a2p_declaration,
        Reason.series_not_allowed,
        Reason.number_not_confirmed,
        Reason.content_category_missing,
        Reason.contact_not_active,
        Reason.suppressed,
        Reason.dnd_unverified,
        Reason.consent_missing,
        Reason.not_a_calling_day,
        Reason.outside_calling_window,
    }
    assert len(result.messages()) == len(result.reasons)
    assert not result.allowed


def test_every_reason_has_a_message() -> None:
    assert set(MESSAGES) == set(Reason)
