"""What the third review found: text that can't be saved, spreadsheets as Excel writes them,
consent proof, a member who leaves, a settled callback, a renamed agent, a given plan."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.modules.contacts.imports import ColumnMapping, ImportError_, read_table, validate_rows
from app.modules.knowledge.extraction import safe_filename
from app.modules.members.roles import Role
from app.tests.conftest import Factory
from app.tests.phase4 import API, contact, mobile, ready_org
from app.tests.test_campaigns import count
from app.tests.test_deleted import QUEUED, _followup, run
from app.tests.test_platform_admin import _admin, admin_on

pytestmark = pytest.mark.usefixtures("clean")
__all__ = ["admin_on"]


@pytest.mark.parametrize("bad", ["\x00", "\ud800"])
async def test_text_that_cannot_be_saved_is_refused(
    client: httpx.AsyncClient, factory: Factory, bad: str
) -> None:
    org = await ready_org(client, factory)
    headers = {**org.h, "Content-Type": "application/json"}
    for path, body in (
        ("/contacts", {"phone": mobile(1), "name": f"Asha{bad}"}),
        ("/contacts", {"phone": mobile(1), "custom_fields": {"city": f"Pune{bad}"}}),
        ("/agents", {"name": f"Asha{bad}"}),
    ):
        # Written as JSON escapes: what a browser sends.
        r = await client.post(f"{API}{path}", content=json.dumps(body), headers=headers)
        assert r.status_code == 422, (path, r.text)
        assert r.json()["error"]["code"] in ("invalid_text", "validation_error")
    r = await client.get(f"{API}/contacts", params={"q": "a\x00"}, headers=org.h)
    assert r.status_code == 422


async def test_a_crash_can_be_read_by_the_web_app(app: FastAPI, client: httpx.AsyncClient) -> None:
    @app.get("/crash")
    async def crash() -> None:
        raise RuntimeError("secret detail")

    origin = app.state.settings.cors_origin_list[0]
    r = await client.get("/crash", headers={"Origin": origin})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    assert r.headers["access-control-allow-origin"] == origin
    assert "secret" not in r.text and r.json()["error"]["request_id"]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-8-sig"])
def test_spreadsheets_saved_as_unicode(encoding: str) -> None:
    data = "Phone\tName\n9876500001\tరవి\n".encode(encoding)
    columns, rows = read_table(data, "csv", 10)
    assert columns == ["Phone", "Name"] and rows == [["9876500001", "రవి"]]


def test_broken_unicode_and_stray_zero_bytes() -> None:
    with pytest.raises(ImportError_, match="CSV UTF-8"):
        read_table(b"\xff\xfeP\x00h\x00o", "csv", 10)
    _, rows = read_table(b"Phone,Name\n9876500001,As\x00ha\n", "csv", 10)
    assert rows == [["9876500001", "Asha"]]


def test_rows_are_numbered_as_excel_shows_them() -> None:
    columns, rows = read_table(b"Phone\nx\n\n9876500001\ny\n9876500001\n", "csv", 10)
    out = validate_rows(columns, rows, ColumnMapping(fields={"phone": "Phone"}))
    assert [r.number for r in out if r.errors] == [2, 5, 6]
    assert out[-1].errors == ["Same number as row 4"]


@pytest.mark.parametrize("text", ["29-11-2026", "29/11/2026", "9/11/2026", "2026-11-29"])
def test_consent_dates_the_indian_way(text: str) -> None:
    mapping = ColumnMapping(fields={"phone": "Phone", "consent_captured_at": "When"})
    (row,) = validate_rows(["Phone", "When"], [["9876500001", text]], mapping)
    day = 9 if text.startswith("9/") else 29
    assert not row.errors
    assert row.values["consent_captured_at"] == datetime(
        2026, 11, day, tzinfo=ZoneInfo("Asia/Kolkata")
    )
    (row,) = validate_rows(["Phone", "When"], [["9876500001", "31/02/2026"]], mapping)
    assert row.errors and "29-11-2026" in row.errors[0]


async def test_consent_proof_cannot_be_only_spaces(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1))
    consent = {"purpose": "service", "source": "paper", "evidence_ref": "   "}
    r = await client.post(f"{API}/contacts/{c['id']}/consents", json=consent, headers=org.h)
    assert r.status_code == 422
    # The words are ours, without the "Value error" of the library.
    assert r.json()["error"]["details"][0]["msg"].startswith("Write where")
    files = {"file": ("a.csv", b"Phone\n9876500009\n", "text/csv")}
    imp = (await client.post(f"{API}/contact-imports", files=files, headers=org.h)).json()
    r = await client.post(
        f"{API}/contact-imports/{imp['id']}/confirm",
        json={"mapping": {"fields": {"phone": "Phone"}}, "consent": consent},
        headers=org.h,
    )
    assert r.status_code == 422


async def test_followups_of_a_removed_member_go_back(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    _, task = await _followup(client, engine, app_engine, settings, org)
    user, member = await factory.user_in(org.id, Role.AGENT)
    url = f"{API}/followups/{task}"
    r = await client.patch(url, json={"assigned_to": str(user.id)}, headers=org.h)
    assert r.json()["assigned_to"] == str(user.id)
    r = await client.delete(f"{API}/orgs/current/members/{member}", headers=org.h)
    assert r.status_code == 204
    left = (await client.get(f"{API}/followups?assigned=none", headers=org.h)).json()["items"]
    assert [t["id"] for t in left] == [task]


@pytest.mark.parametrize("status", ["done", "cancelled"])
async def test_a_settled_followup_places_no_callback(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    status: str,
) -> None:
    org = await ready_org(client, factory)
    _, task = await _followup(client, engine, app_engine, settings, org)
    url = f"{API}/followups/{task}"
    at = {"at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    assert (await client.post(f"{url}/callback", json=at, headers=org.h)).status_code == 200
    assert await count(engine, QUEUED) == 1
    r = await client.patch(url, json={"status": status}, headers=org.h)
    assert r.status_code == 200 and r.json()["callback_status"] == "cancelled"
    assert await count(engine, QUEUED) == 0


async def test_a_renamed_agent_is_one_line_in_the_reports(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    await _followup(client, engine, app_engine, settings, org)
    # The same agent, published again under another name, with a call on each version.
    await run(
        engine,
        "INSERT INTO agent_versions SELECT (jsonb_populate_record(v, jsonb_build_object("
        "'id', gen_random_uuid(), 'version_no', v.version_no + 1, 'name', 'New'))).* "
        "FROM agent_versions v",
    )
    await run(
        engine,
        "INSERT INTO calls SELECT (jsonb_populate_record(c, jsonb_build_object("
        "'id', gen_random_uuid(), 'idempotency_key', 'x', 'provider_call_id', NULL, "
        "'agent_version_id', (SELECT id FROM agent_versions WHERE name = 'New')))).* FROM calls c",
    )
    await run(engine, "UPDATE agents SET name = 'New'")
    r = await client.get(f"{API}/analytics/summary", headers=org.h)
    assert [(g["name"], g["calls"]) for g in r.json()["by_agent"]] == [("New", 2)]


async def test_a_given_plan_starts_with_its_full_credits(
    client: httpx.AsyncClient, factory: Factory, admin_on: None
) -> None:
    owner = await factory.user()
    org = await factory.org(owner, plan="trial")
    admin = await _admin(factory)
    url = f"{API}/admin/orgs/{org}"
    r = await client.put(f"{url}/credits", json={"credits_left": 0, "note": ""}, headers=admin)
    assert r.status_code == 200, r.text
    r = await client.post(f"{url}/plan", json={"code": "starter"}, headers=admin)
    assert r.status_code == 200, r.text
    billing = (await client.get(f"{API}/billing", headers=factory.headers(owner, org))).json()
    assert billing["minutes"]["limit"] == 1000 and billing["minutes"]["used"] == 0


def test_file_names_keep_vowel_signs() -> None:
    assert safe_filename("ధరల పట్టిక.pdf") == "ధరల పట్టిక.pdf"
    assert safe_filename("क़ीमत सूची.pdf") == "क़ीमत सूची.pdf"
    assert safe_filename("a/b?c*.pdf") == "b_c_.pdf"
