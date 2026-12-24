"""Contacts, consent, suppression, opt-out, erasure, timeline; and the compliance endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.phones import InvalidPhone, classify_calling_number, mask, normalize_in
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.members.roles import Role
from app.tests.conftest import Factory
from app.tests.phase4 import API, as_role, contact, mobile, ready_org, started

pytestmark = pytest.mark.usefixtures("clean")


# ---------- phone numbers (pure) ----------


@pytest.mark.parametrize(
    ("raw", "e164"),
    [
        ("9876543210", "+919876543210"),
        ("+91 98765 43210", "+919876543210"),
        ("098765-43210", "+919876543210"),
        ("080 4567 8901", "+918045678901"),
    ],
)
def test_indian_numbers_normalise_to_e164(raw: str, e164: str) -> None:
    assert normalize_in(raw) == e164


@pytest.mark.parametrize("raw", ["", "12345", "+14155550123", "1800 123 4567", "abc", "9" * 40])
def test_invalid_or_foreign_numbers_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidPhone):
        normalize_in(raw)


@pytest.mark.parametrize(
    ("raw", "why"),
    [
        ("98765432101", "This number has 11 digits. An Indian mobile number has 10."),
        ("987654321", "This number has 9 digits. An Indian mobile number has 10."),
        ("9" * 25, "This number has 25 digits. An Indian mobile number has 10."),
        (
            "+91 98765 432101",
            "This number has 11 digits after the +91. An Indian mobile number has 10.",
        ),
        ("098765432101", "This number has 11 digits after the 0. An Indian mobile number has 10."),
        (
            "5555555555",
            "Not a valid Indian phone number. A mobile number starts with 6, 7, 8 or 9.",
        ),
        ("abc", "Not a phone number."),
        ("+14155550123", "Only Indian (+91) numbers can be called."),
    ],
)
def test_the_error_says_what_is_wrong_with_the_number(raw: str, why: str) -> None:
    with pytest.raises(InvalidPhone) as e:
        normalize_in(raw)
    assert str(e.value) == why


@pytest.mark.parametrize(
    ("raw", "series"),
    [
        ("1401234567", "140"),
        ("+91 1600123456", "1600"),
        ("1601234567", "1601"),
        ("080 4567 8901", "landline"),
        ("9876543210", "other"),
    ],
)
def test_calling_number_series(raw: str, series: str) -> None:
    assert classify_calling_number(raw)[1] == series


def test_mask_keeps_only_the_last_four_digits() -> None:
    assert mask("+919876543210") == "+91******3210"


# ---------- contacts ----------


async def test_contact_crud_dedupe_and_tags(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    r = await client.post(
        f"{API}/contacts",
        json={
            "phone": "98765 43210",
            "name": " Ravi  ",
            "tags": ["Hot Lead", "hot lead", "vip"],
            "custom_fields": {"budget_lakh": 80, "city": "Hyderabad"},
            "language": "te-IN",
        },
        headers=org.h,
    )
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["phone_e164"] == "+919876543210" and c["name"] == "Ravi"
    assert c["tags"] == ["hot lead", "vip"]
    dup = await client.post(f"{API}/contacts", json={"phone": "+919876543210"}, headers=org.h)
    assert dup.status_code == 409 and dup.json()["error"]["details"]["contact_id"] == c["id"]
    r = await client.patch(
        f"{API}/contacts/{c['id']}", json={"tags": ["vip"], "name": "Ravi K"}, headers=org.h
    )
    assert r.json()["tags"] == ["vip"] and r.json()["name"] == "Ravi K"
    listed = (await client.get(f"{API}/contacts?tag=vip", headers=org.h)).json()["items"]
    assert [x["id"] for x in listed] == [c["id"]]
    found = (await client.get(f"{API}/contacts?q=43210", headers=org.h)).json()["items"]
    assert len(found) == 1
    tags = (await client.get(f"{API}/contacts/tags", headers=org.h)).json()
    assert tags == [{"tag": "vip", "count": 1}]
    assert (await client.delete(f"{API}/contacts/{c['id']}", headers=org.h)).status_code == 204
    assert (await client.get(f"{API}/contacts/{c['id']}", headers=org.h)).status_code == 404
    # The number can be added again after a delete.
    again = await client.post(f"{API}/contacts", json={"phone": "9876543210"}, headers=org.h)
    assert again.status_code == 201


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"phone": "12345"}, "phone"),
        ({"phone": "9876543210", "timezone": "Mars/Base"}, "timezone"),
        ({"phone": "9876543210", "language": "hindi"}, "language"),
        ({"phone": "9876543210", "custom_fields": {"Bad Key": 1}}, "custom_fields"),
        ({"phone": "9876543210", "custom_fields": {"x": {"nested": 1}}}, "custom_fields"),
    ],
)
async def test_contact_validation(
    client: httpx.AsyncClient, factory: Factory, body: dict[str, object], field: str
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(f"{API}/contacts", json=body, headers=org.h)
    assert r.status_code == 422
    assert field in r.text


async def test_viewer_reads_but_cannot_write(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1))
    viewer = await as_role(factory, org, Role.VIEWER)
    assert (await client.get(f"{API}/contacts/{c['id']}", headers=viewer)).status_code == 200
    r = await client.post(f"{API}/contacts", json={"phone": mobile(2)}, headers=viewer)
    assert r.status_code == 403
    manager = await as_role(factory, org, Role.MANAGER)
    r = await client.post(f"{API}/contacts/{c['id']}/erase", headers=manager)
    assert r.status_code == 403  # erasure needs an admin


async def test_other_org_cannot_see_contacts(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1))
    other = await ready_org(client, factory)
    assert (await client.get(f"{API}/contacts/{c['id']}", headers=other.h)).status_code == 404
    assert (await client.get(f"{API}/contacts", headers=other.h)).json()["items"] == []
    # The same number is a separate contact in another org.
    r = await client.post(f"{API}/contacts", json={"phone": mobile(1)}, headers=other.h)
    assert r.status_code == 201


# ---------- consent ----------


async def test_consent_validity_per_purpose(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1), purpose=None)
    captured = datetime.now(UTC) - timedelta(days=2)
    expected = {"service": timedelta(days=7), "promotional": timedelta(days=180)}
    for purpose, validity in expected.items():
        r = await client.post(
            f"{API}/contacts/{c['id']}/consents",
            json={
                "purpose": purpose,
                "source": "web_form",
                "evidence_ref": "form-9",
                "captured_at": captured.isoformat(),
            },
            headers=org.h,
        )
        assert r.status_code == 201
        body = r.json()
        got = datetime.fromisoformat(body["expires_at"]) - datetime.fromisoformat(
            body["captured_at"]
        )
        assert got == validity and body["valid"] is True
    detail = (await client.get(f"{API}/contacts/{c['id']}", headers=org.h)).json()
    assert detail["consent_purposes"] == ["promotional", "service"]


async def test_old_or_future_consent(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1), purpose=None)
    base = {"purpose": "service", "source": "ivr", "evidence_ref": "ivr-log-1"}
    old = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    r = await client.post(
        f"{API}/contacts/{c['id']}/consents", json={**base, "captured_at": old}, headers=org.h
    )
    assert r.status_code == 201 and r.json()["valid"] is False  # recorded, but expired
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    r = await client.post(
        f"{API}/contacts/{c['id']}/consents", json={**base, "captured_at": future}, headers=org.h
    )
    assert r.status_code == 422


async def test_consent_rows_are_evidence_and_only_revocation_changes_them(
    client: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1))
    consent_id = (await client.get(f"{API}/contacts/{c['id']}", headers=org.h)).json()["consents"][
        0
    ]["id"]
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        with pytest.raises(DBAPIError, match="permission denied"):
            await s.execute(
                text("UPDATE contact_consent_records SET expires_at = now() + interval '9 years'")
            )
    r = await client.post(
        f"{API}/contacts/{c['id']}/consents/{consent_id}/revoke",
        json={"reason": "asked to stop"},
        headers=org.h,
    )
    assert r.json()["revoked_at"] is not None and r.json()["valid"] is False


# ---------- suppression, opt-out, erasure ----------


async def test_opt_out_suppresses_revokes_and_cancels(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1))
    await started(client, org)
    r = await client.post(f"{API}/contacts/{c['id']}/opt-out", json={}, headers=org.h)
    assert r.json() == {"suppressed": True, "consents_revoked": 1, "calls_cancelled": 1}
    detail = (await client.get(f"{API}/contacts/{c['id']}", headers=org.h)).json()
    assert detail["status"] == "do_not_call" and detail["suppressed"] is True
    assert detail["consent_purposes"] == []
    again = await client.post(f"{API}/contacts/{c['id']}/opt-out", json={}, headers=org.h)
    assert again.json()["consents_revoked"] == 0  # safe to repeat
    supp = (await client.get(f"{API}/suppressions", headers=org.h)).json()["items"]
    assert [s["reason"] for s in supp] == ["opt_out"]
    timeline = (await client.get(f"{API}/contacts/{c['id']}/timeline", headers=org.h)).json()
    titles = [i["title"] for i in timeline]
    assert "Opted out" in titles and "Consent recorded" in titles
    assert any(t.startswith("Call attempt 1") for t in titles)


async def test_manual_suppression_and_removal_rules(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(
        f"{API}/suppressions",
        json={"phone": "98765 00001", "note": "asked by email"},
        headers=org.h,
    )
    assert r.status_code == 201
    supp = (await client.get(f"{API}/suppressions?q=00001", headers=org.h)).json()["items"]
    assert len(supp) == 1 and supp[0]["phone_e164"] == "+919876500001"
    manager = await as_role(factory, org, Role.MANAGER)
    url, why = f"{API}/suppressions/{supp[0]['id']}/remove", {"reason": "He asked by email"}
    r = await client.post(url, json=why, headers=manager)
    assert r.status_code == 403
    for no_reason in ({}, {"reason": "  "}):
        assert (await client.post(url, json=no_reason, headers=org.h)).status_code == 422
    r = await client.post(url, json=why, headers=org.h)
    assert r.status_code == 204
    log = (await client.get(f"{API}/audit-logs", headers=org.h)).json()["items"]
    removed = next(a for a in log if a["action"] == "suppression.removed")
    assert removed["after"] == {"why": "He asked by email"}
    r = await client.post(
        f"{API}/suppressions", json={"phone": "98765 00002", "reason": "complaint"}, headers=org.h
    )
    locked = (await client.get(f"{API}/suppressions?q=00002", headers=org.h)).json()["items"][0]
    r = await client.post(f"{API}/suppressions/{locked['id']}/remove", json=why, headers=org.h)
    assert r.status_code == 409


async def test_an_erased_person_stays_on_the_list_for_good(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    """Also when they had opted out before, which alone could be undone."""
    org = await ready_org(client, factory)
    phone = {"phone": "98765 00001"}
    await client.post(f"{API}/suppressions", json=phone, headers=org.h)
    await client.post(f"{API}/contacts/erase-by-phone", json=phone, headers=org.h)
    entry = (await client.get(f"{API}/suppressions", headers=org.h)).json()["items"][0]
    assert entry["reason"] == "erasure"
    r = await client.post(
        f"{API}/suppressions/{entry['id']}/remove", json={"reason": "changed"}, headers=org.h
    )
    assert r.status_code == 409


async def test_erasure_removes_personal_data_but_keeps_the_number_suppressed(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(
        f"{API}/contacts",
        json={"phone": mobile(1), "name": "Anita", "email": "anita@example.com", "tags": ["x"]},
        headers=org.h,
    )
    c = r.json()
    await client.post(
        f"{API}/contacts/{c['id']}/consents",
        json={"purpose": "service", "source": "paper", "evidence_ref": "scan-1"},
        headers=org.h,
    )
    await started(client, org)
    assert (await client.post(f"{API}/contacts/{c['id']}/erase", headers=org.h)).status_code == 204
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT phone_e164, name, email, status FROM contacts WHERE id = :i"),
                {"i": c["id"]},
            )
        ).one()
        calls = (await conn.execute(text("SELECT to_e164, status FROM calls"))).all()
        supp = (await conn.execute(text("SELECT reason FROM suppression_list"))).scalars().all()
    assert tuple(row) == (None, "", None, "erased")
    assert [tuple(x) for x in calls] == [(None, "cancelled")]
    assert supp == ["erasure"]
    # Re-adding the number is allowed, but it stays suppressed.
    again = await client.post(f"{API}/contacts", json={"phone": mobile(1)}, headers=org.h)
    assert again.json()["suppressed"] is True


# ---------- compliance profile and numbers ----------


async def test_compliance_profile_defaults_and_validation(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    user = await factory.user()
    org = await factory.org(user)
    h = factory.headers(user, org)
    blank = (await client.get(f"{API}/compliance/profile", headers=h)).json()
    assert blank["kyc_status"] == "not_started"
    assert blank["a2p_declaration_status"] == "not_declared"
    bad = {"kyc_status": "approved", "a2p_declaration_status": "confirmed"}
    r = await client.put(f"{API}/compliance/profile", json=bad, headers=h)
    assert r.status_code == 422  # a confirmed declaration needs its date
    ok = {**bad, "a2p_declared_at": "2026-11-20", "is_bfsi": True, "bfsi_regulator": "rbi"}
    r = await client.put(f"{API}/compliance/profile", json=ok, headers=h)
    assert r.status_code == 200 and r.json()["is_bfsi"] is True
    ref = (await client.get(f"{API}/compliance/reference", headers=h)).json()
    assert ref["series"]["140"] == ["promotional"]
    assert ref["content_categories"][1] == {"key": "real_estate", "code": 2, "label": "Real estate"}
    assert ref["consent_validity"]["service_days"] == 7


async def test_only_admins_change_compliance(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    manager = await as_role(factory, org, Role.MANAGER)
    r = await client.put(
        f"{API}/compliance/profile",
        json={"kyc_status": "approved", "a2p_declaration_status": "not_declared"},
        headers=manager,
    )
    assert r.status_code == 403
    r = await client.post(f"{API}/phone-numbers", json={"number": "1601999999"}, headers=manager)
    assert r.status_code == 403


async def test_calling_numbers(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    r = await client.post(f"{API}/phone-numbers", json={"number": "080 4567 8901"}, headers=org.h)
    landline = r.json()
    assert landline["series"] == "landline" and landline["dlt_header_status"] == "not_required"
    assert landline["allowed_categories"] == ["service", "transactional"]
    r = await client.post(f"{API}/phone-numbers", json={"number": "98765 43210"}, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "number_series_not_allowed"
    r = await client.post(f"{API}/phone-numbers", json={"number": "080 4567 8901"}, headers=org.h)
    assert r.status_code == 409
    other = await ready_org(client, factory)
    r = await client.post(f"{API}/phone-numbers", json={"number": "080 4567 8901"}, headers=other.h)
    assert r.status_code == 409  # a calling number belongs to one organization
    r = await client.patch(
        f"{API}/phone-numbers/{landline['id']}",
        json={"a2p_declared": True, "status": "inactive"},
        headers=org.h,
    )
    assert r.json()["a2p_declared"] is True and r.json()["status"] == "inactive"
    numbers = (await client.get(f"{API}/phone-numbers", headers=org.h)).json()
    assert len(numbers) == 2
