"""Platform admin (PLATFORM_ADMIN_EMAILS): every business, KYC/DLT review, plans, credits, packs."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.modules.agents.voice_test import TEST_TICKET_PREFIX
from app.modules.members.roles import Role
from app.tests.conftest import Factory, MemoryEmailSender
from app.tests.phase4 import API, READY_AGENT

ADMIN_EMAIL = "boss@vakta.example"


@pytest.fixture
async def admin_on(app: FastAPI, settings: ApiSettings, engine: AsyncEngine) -> AsyncIterator[None]:
    app.state.settings = settings.model_copy(update={"platform_admin_emails": ADMIN_EMAIL})
    yield
    app.state.settings = settings
    async with engine.begin() as conn:  # global tables the tests changed
        await conn.execute(text("DELETE FROM credit_packs"))
        await conn.execute(text("DELETE FROM platform_settings"))
        await conn.execute(
            text(
                "DELETE FROM subscriptions WHERE plan_id IN "
                "(SELECT id FROM plans WHERE code LIKE 'test-%')"
            )
        )
        await conn.execute(text("DELETE FROM plans WHERE code LIKE 'test-%'"))


async def _admin(factory: Factory) -> dict[str, str]:
    return factory.headers(await factory.user(ADMIN_EMAIL))


async def test_admin_area_is_hidden_from_others(
    client: httpx.AsyncClient, factory: Factory, admin_on: None
) -> None:
    owner = await factory.user()
    await factory.org(owner)
    r = await client.get(f"{API}/admin/orgs", headers=factory.headers(owner))
    assert r.status_code == 404
    me = (await client.get(f"{API}/auth/me", headers=factory.headers(owner))).json()
    assert me["platform_admin"] is False
    # The right email but not confirmed: not an admin (anyone could sign up with it).
    unconfirmed = await factory.user(ADMIN_EMAIL, verified=False)
    r = await client.get(f"{API}/admin/orgs", headers=factory.headers(unconfirmed))
    assert r.status_code == 404


async def test_admin_picks_the_models_for_everyone(
    client: httpx.AsyncClient,
    factory: Factory,
    app: FastAPI,
    admin_on: None,
) -> None:
    owner = await factory.user()
    h = factory.headers(owner, await factory.org(owner))
    # An agent published before the change.
    r = await client.post(f"{API}/agents", json={"name": "Asha", "config": READY_AGENT}, headers=h)
    agent = f"{API}/agents/{r.json()['id']}"
    version = (await client.post(f"{agent}/publish", json={}, headers=h)).json()
    url = f"{API}/admin/providers"
    assert (await client.get(url, headers=h)).status_code == 404
    assert (await client.put(url, json={}, headers=h)).status_code == 404
    admin = await _admin(factory)
    r = await client.get(url, headers=admin)
    assert r.status_code == 200 and len(r.json()["options"]["llm"]) > 1
    choice = r.json()["chosen"] | {"llm": {"provider": "openai", "model": "gpt-5.4-mini"}}

    app.state.settings = app.state.settings.model_copy(update={"openai_api_key": SecretStr("")})
    r = await client.put(url, json=choice, headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "provider_key_missing"
    app.state.settings = app.state.settings.model_copy(update={"openai_api_key": SecretStr("k")})
    assert (await client.put(url, json=choice, headers=admin)).status_code == 200
    unknown = choice | {"llm": {"provider": "openai", "model": "gpt-x"}}
    assert (await client.put(url, json=unknown, headers=admin)).status_code == 422

    # The old agent runs on it at once; the business sees no list to choose from.
    r = await client.post(
        f"{agent}/test/voice-session",
        json={"version_id": version["id"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    ticket = json.loads(await app.state.redis.get(TEST_TICKET_PREFIX + r.json()["ticket"]))
    assert ticket["config"]["providers"]["llm"]["model"] == "gpt-5.4-mini"
    catalog = (await client.get(f"{API}/agents/catalog", headers=h)).json()
    assert [o["label"] for o in catalog["llm"]] == ["Standard"]


async def test_admin_reviews_compliance_and_numbers(
    client: httpx.AsyncClient, factory: Factory, admin_on: None
) -> None:
    owner = await factory.user()
    org = await factory.org(owner, name="Shop")
    h = factory.headers(owner, org)
    admin = await _admin(factory)
    me = (await client.get(f"{API}/auth/me", headers=admin)).json()
    assert me["platform_admin"] is True and me["memberships"] == []

    # The business can submit KYC but not approve it itself.
    profile = {"kyc_status": "approved", "a2p_declaration_status": "not_declared"}
    r = await client.put(f"{API}/compliance/profile", json=profile, headers=h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "needs_platform_review"
    profile = {**profile, "kyc_status": "submitted", "kyc_document_type": "gst"}
    r = await client.put(f"{API}/compliance/profile", json=profile, headers=h)
    assert r.status_code == 200
    ref = (await client.get(f"{API}/compliance/reference", headers=h)).json()
    assert ref["platform_review"] is True
    # A number it adds waits for the DLT header review, even if it says "approved".
    r = await client.post(
        f"{API}/phone-numbers",
        json={"number": "1601555001", "dlt_header_status": "approved"},
        headers=h,
    )
    assert r.status_code == 201 and r.json()["dlt_header_status"] == "pending"
    number_id = r.json()["id"]
    r = await client.patch(
        f"{API}/phone-numbers/{number_id}", json={"dlt_header_status": "approved"}, headers=h
    )
    assert r.status_code == 403

    summary = (await client.get(f"{API}/admin/summary", headers=admin)).json()
    assert summary["businesses"] == 1 and summary["kyc_waiting"] == 1
    assert summary["numbers_waiting"] == 1
    rows = (await client.get(f"{API}/admin/orgs", headers=admin)).json()
    assert [r["name"] for r in rows] == ["Shop"] and rows[0]["owner_email"] == owner.email

    r = await client.patch(
        f"{API}/admin/orgs/{org}/compliance",
        json={"kyc_status": "approved", "a2p_declaration_status": "confirmed"},
        headers=admin,
    )
    assert r.status_code == 200 and r.json()["kyc_status"] == "approved"
    assert r.json()["a2p_declared_at"] is not None
    r = await client.patch(
        f"{API}/admin/orgs/{org}/numbers/{number_id}",
        json={"dlt_header_status": "approved", "a2p_declared": True},
        headers=admin,
    )
    assert r.status_code == 200 and r.json()["dlt_header_status"] == "approved"
    r = await client.post(
        f"{API}/admin/orgs/{org}/numbers", json={"number": "1600555002"}, headers=admin
    )
    assert r.status_code == 201
    numbers = (await client.get(f"{API}/admin/numbers", headers=admin)).json()
    assert {n["organization_name"] for n in numbers} == {"Shop"} and len(numbers) == 2
    # The business sees the approval.
    assert (await client.get(f"{API}/compliance/profile", headers=h)).json()["kyc_status"] == (
        "approved"
    )
    # New documents after approval need a new review.
    profile = {**profile, "kyc_status": "approved", "kyc_reference": "29ABCDE1234F1Z5"}
    r = await client.put(f"{API}/compliance/profile", json=profile, headers=h)
    assert r.status_code == 200 and r.json()["kyc_status"] == "submitted"
    detail = (await client.get(f"{API}/admin/orgs/{org}", headers=admin)).json()
    assert detail["profile"]["kyc_status"] == "submitted" and len(detail["numbers"]) == 2
    r = await client.get(f"{API}/admin/orgs/{uuid.uuid4()}", headers=admin)
    assert r.status_code == 404


async def test_admin_plans_credits_and_packs(
    client: httpx.AsyncClient, factory: Factory, admin_on: None
) -> None:
    owner = await factory.user()
    org = await factory.org(owner, plan="trial")
    h = factory.headers(owner, org)
    admin = await _admin(factory)

    plan = {
        "code": "test-pro",
        "name": "Pro",
        "minutes_per_month": 5000,
        "max_concurrent_calls": 20,
        "max_agents": 50,
        "max_seats": 25,
        "price_inr_month": "9999.00",
    }
    r = await client.post(f"{API}/admin/plans", json=plan, headers=admin)
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/admin/plans", json=plan, headers=admin)
    assert r.status_code == 409
    r = await client.patch(
        f"{API}/admin/plans/test-pro", json={"price_inr_month": "8999"}, headers=admin
    )
    assert r.status_code == 200 and r.json()["price_inr_month"] == "8999.00"
    r = await client.patch(f"{API}/admin/plans/trial", json={"active": False}, headers=admin)
    assert r.status_code == 409  # new businesses start on it

    r = await client.post(f"{API}/admin/orgs/{org}/plan", json={"code": "test-pro"}, headers=admin)
    assert r.status_code == 200 and r.json()["plan_code"] == "test-pro"
    assert r.json()["credits_limit"] == 5000
    plans = (await client.get(f"{API}/admin/plans", headers=admin)).json()
    assert next(p for p in plans if p["code"] == "test-pro")["businesses"] == 1

    r = await client.post(
        f"{API}/admin/orgs/{org}/credits", json={"credits": 250, "note": "pilot"}, headers=admin
    )
    assert r.status_code == 200 and r.json()["credits_limit"] == 5250
    billing = (await client.get(f"{API}/billing", headers=h)).json()
    assert billing["plan"]["code"] == "test-pro" and billing["minutes"]["limit"] == 5250

    packs = (await client.get(f"{API}/admin/credit-packs", headers=admin)).json()
    assert packs["saved"] is False and packs["packs"][0]["code"] == "starter"
    new = {"packs": [{"code": "mini", "credits": 50, "rupees": 199}]}
    r = await client.put(f"{API}/admin/credit-packs", json=new, headers=admin)
    assert r.status_code == 200 and r.json()["saved"] is True
    shop = (await client.get(f"{API}/billing/credits/packs", headers=h)).json()
    assert shop["packs"] == [{"code": "mini", "credits": 50, "rupees": 199}]
    dup = {"packs": [new["packs"][0], new["packs"][0]]}
    assert (
        await client.put(f"{API}/admin/credit-packs", json=dup, headers=admin)
    ).status_code == 422


async def test_unlink_number_and_add_it_to_another_business(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    first_owner = await factory.user()
    first = await factory.org(first_owner, name="Old shop")
    h1 = factory.headers(first_owner, first)
    second_owner = await factory.user()
    second = await factory.org(second_owner, name="New shop")
    h2 = factory.headers(second_owner, second)

    r = await client.post(f"{API}/phone-numbers", json={"number": "8031990069"}, headers=h1)
    assert r.status_code == 201 and r.json()["series"] == "landline"
    number_id = r.json()["id"]
    r = await client.post(f"{API}/phone-numbers", json={"number": "080 3199 0069"}, headers=h2)
    assert r.status_code == 409  # one business at a time
    # Another business can't remove it (it can't even see it).
    assert (await client.delete(f"{API}/phone-numbers/{number_id}", headers=h2)).status_code == 404
    viewer, _ = await factory.user_in(first, Role.MANAGER)
    r = await client.delete(
        f"{API}/phone-numbers/{number_id}", headers=factory.headers(viewer, first)
    )
    assert r.status_code == 403

    assert (await client.delete(f"{API}/phone-numbers/{number_id}", headers=h1)).status_code == 204
    assert (await client.get(f"{API}/phone-numbers", headers=h1)).json() == []
    r = await client.post(f"{API}/phone-numbers", json={"number": "8031990069"}, headers=h2)
    assert r.status_code == 201 and r.json()["e164"] == "+918031990069"


async def test_admin_unlinks_number(
    client: httpx.AsyncClient, factory: Factory, admin_on: None
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    admin = await _admin(factory)
    r = await client.post(
        f"{API}/admin/orgs/{org}/numbers", json={"number": "1601555009"}, headers=admin
    )
    number_id = r.json()["id"]
    r = await client.delete(f"{API}/admin/orgs/{org}/numbers/{number_id}", headers=admin)
    assert r.status_code == 204
    assert (await client.get(f"{API}/admin/numbers", headers=admin)).json() == []


async def test_a_landline_waits_until_the_admin_confirms_it(
    client: httpx.AsyncClient, factory: Factory, admin_on: None
) -> None:
    """Anybody can type any landline: it can call only once Vakta confirmed whose it is."""
    owner = await factory.user()
    org = await factory.org(owner, name="Shop")
    h = factory.headers(owner, org)
    admin = await _admin(factory)
    r = await client.post(f"{API}/phone-numbers", json={"number": "04023456789"}, headers=h)
    assert r.status_code == 201 and r.json()["dlt_header_status"] == "pending"
    url = f"/phone-numbers/{r.json()['id']}"
    r = await client.patch(f"{API}{url}", json={"dlt_header_status": "not_required"}, headers=h)
    assert r.json()["dlt_header_status"] == "pending"  # not theirs to change
    r = await client.patch(
        f"{API}/admin/orgs/{org}/numbers/{url.rsplit('/', 1)[1]}",
        json={"dlt_header_status": "approved"},
        headers=admin,
    )
    assert r.status_code == 200 and r.json()["dlt_header_status"] == "approved"


async def test_the_owner_gets_an_email_about_documents_and_numbers(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender, admin_on: None
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    await factory.user_in(org, Role.MANAGER)  # not told
    h, url = await _admin(factory), f"{API}/admin/orgs/{org}"

    async def subjects(method: str, path: str, body: dict[str, str]) -> list[str]:
        outbox.sent.clear()
        r = await client.request(method, f"{url}{path}", json=body, headers=h)
        assert r.status_code in (200, 201), r.text
        assert {m.to for m in outbox.sent} <= {owner.email}
        return [m.subject for m in outbox.sent]

    docs = ("PATCH", "/compliance")
    assert await subjects(*docs, {"kyc_status": "submitted"}) == []
    needs = await subjects(*docs, {"kyc_status": "rejected", "reason": "Old GST"})
    assert needs == ["Your business documents need a change"]
    ok = await subjects(*docs, {"kyc_status": "approved"})
    assert ok == ["Your business documents are approved"]
    assert await subjects(*docs, {"kyc_status": "approved"}) == []  # nothing changed

    assert await subjects("POST", "/numbers", {"number": "+911409876543"}) == []  # waiting
    row = (await client.get(url, headers=h)).json()["numbers"][0]
    one = ("PATCH", f"/numbers/{row['id']}")
    ready = await subjects(*one, {"dlt_header_status": "approved"})
    assert ready == ["Your calling number is ready"]
    assert await subjects(*one, {"label": "Main"}) == []
    no = await subjects(*one, {"dlt_header_status": "rejected", "reason": "Not yours"})
    assert no == ["Your calling number was not approved"]
    assert "Reason: Not yours\n" in outbox.sent[0].text


async def test_a_rejection_needs_a_reason_and_the_business_reads_it(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender, admin_on: None
) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    h, admin, url = factory.headers(owner, org), await _admin(factory), f"{API}/admin/orgs/{org}"
    for reason in ({}, {"reason": "  "}, {"reason": "x" * 301}):
        r = await client.patch(
            f"{url}/compliance", json={"kyc_status": "rejected"} | reason, headers=admin
        )
        assert r.status_code == 422, r.text
    body = {"kyc_status": "rejected", "reason": " The GST number has a wrong digit. "}
    assert (await client.patch(f"{url}/compliance", json=body, headers=admin)).status_code == 200
    assert "Reason: The GST number has a wrong digit.\n" in outbox.sent[-1].text
    profile = f"{API}/compliance/profile"
    p = (await client.get(profile, headers=h)).json()
    assert p["kyc_reject_reason"] == "The GST number has a wrong digit."
    # Another part saved keeps it; sending new documents clears it.
    keep = {k: v for k, v in p.items() if k not in ("kyc_reject_reason", "updated_at")}
    r = await client.put(profile, json=keep | {"dlt_pe_id": "PE1"}, headers=h)
    assert r.status_code == 200 and r.json()["kyc_reject_reason"] == p["kyc_reject_reason"]
    r = await client.put(profile, json=keep | {"kyc_status": "submitted"}, headers=h)
    assert r.json()["kyc_reject_reason"] is None

    n = (
        await client.post(f"{API}/phone-numbers", json={"number": "04023456789"}, headers=h)
    ).json()
    one = f"{url}/numbers/{n['id']}"
    r = await client.patch(one, json={"dlt_header_status": "rejected"}, headers=admin)
    assert r.status_code == 422
    body = {"dlt_header_status": "rejected", "reason": "This number is not connected."}
    assert (await client.patch(one, json=body, headers=admin)).status_code == 200
    mine = (await client.get(f"{API}/phone-numbers", headers=h)).json()[0]
    assert mine["reject_reason"] == "This number is not connected."
    r = await client.patch(one, json={"dlt_header_status": "approved"}, headers=admin)
    assert r.json()["reject_reason"] is None


async def test_platform_admins_are_told_once_that_something_waits(
    client: httpx.AsyncClient, app: FastAPI, factory: Factory, outbox: MemoryEmailSender,
    admin_on: None,
) -> None:  # fmt: skip
    owner = await factory.user()
    org = await factory.org(owner)
    h, admin = factory.headers(owner, org), await _admin(factory)
    profile = f"{API}/compliance/profile"

    async def told(status: str, ref: str) -> list[str]:
        outbox.sent.clear()
        body = {
            "kyc_status": status, "kyc_document_type": "gst", "kyc_reference": ref,
            "a2p_declaration_status": "not_declared",
        }  # fmt: skip
        r = await client.put(profile, json=body, headers=h)
        assert r.status_code == 200, r.text
        assert {m.to for m in outbox.sent} <= {ADMIN_EMAIL}
        return [m.subject for m in outbox.sent]

    assert await told("not_started", "36A") == []
    first = await told("submitted", "36A")
    assert len(first) == 1 and first[0].startswith("Check the documents of ")
    assert outbox.sent[0].text.count("/admin") == 1
    assert await told("submitted", "36A") == []
    assert await told("submitted", "36B") == []  # still waiting: no second email
    assert await told("not_started", "36B") == [] and await told("submitted", "36B") == []
    review = f"{API}/admin/orgs/{org}/compliance"
    body = {"kyc_status": "rejected", "reason": "Wrong number"}
    assert (await client.patch(review, json=body, headers=admin)).status_code == 200
    assert len(await told("submitted", "36C")) == 1  # a new round

    outbox.sent.clear()
    r = await client.post(f"{API}/phone-numbers", json={"number": "04023456789"}, headers=h)
    assert r.status_code == 201
    assert [m.to for m in outbox.sent] == [ADMIN_EMAIL]
    assert "+914023456789" in outbox.sent[0].text
    outbox.sent.clear()
    await client.patch(f"{API}/phone-numbers/{r.json()['id']}", json={"label": "x"}, headers=h)
    assert outbox.sent == []

    # Nobody set as platform admin: nothing is sent.
    app.state.settings = app.state.settings.model_copy(update={"platform_admin_emails": ""})
    assert await told("submitted", "36D") == []
