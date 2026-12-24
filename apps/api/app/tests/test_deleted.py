"""Nobody is rung for something that was deleted: a contact (campaign, retry, callback, instant
lead, "Call now") or an agent (campaign, instant leads, incoming calls); and erasing a person
clears everything this business holds about the number, never another business's."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.modules.campaigns.dispatcher import dispatch_once
from app.modules.members.roles import Role
from app.modules.telephony.fake import FakeProvider
from app.tests.conftest import Factory
from app.tests.phase4 import (
    API,
    Org,
    as_role,
    calling_hours,
    campaign,
    contact,
    deps,
    mobile,
    ready_org,
    started,
)
from app.tests.test_campaigns import count, play
from app.tests.test_instant import hook_path, live_org

pytestmark = pytest.mark.usefixtures("clean")

QUEUED = "SELECT count(*) FROM calls WHERE status = 'queued'"


async def run(engine: AsyncEngine, sql: str, **params: Any) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(sql), params)


async def delete(client: httpx.AsyncClient, org: Org, contact_id: str) -> None:
    r = await client.delete(f"{API}/contacts/{contact_id}", headers=org.h)
    assert r.status_code == 204, r.text


# ---------- a deleted contact ----------


async def test_deleted_contact_is_not_dialled_by_a_campaign(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    gone = await contact(client, org, mobile(1))
    missed = await contact(client, org, mobile(2))
    await started(client, org)
    await delete(client, org, gone["id"])
    assert await count(engine, QUEUED) == 1  # its waiting call was cancelled
    # A call that cancelling missed: the check before every dial stops it.
    await run(engine, "UPDATE contacts SET deleted_at = now() WHERE id = :i", i=missed["id"])
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert provider.dialled == []
    assert (
        await count(
            engine,
            "SELECT count(*) FROM calls WHERE status = 'blocked_compliance' "
            "AND 'contact_not_active' = ANY(blocked_reasons)",
        )
        == 1
    )


@pytest.mark.parametrize("last", [6, 0])
async def test_contact_deleted_during_a_live_call_is_not_rung_again(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    last: int,
) -> None:
    """6 = no answer, which is normally tried again."""
    org = await ready_org(client, factory)
    c = await contact(client, org, mobile(1, last))
    await started(client, org, max_attempts=3)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert len(provider.dialled) == 1
    await delete(client, org, c["id"])
    await play(app_engine, settings, org, provider.dialled[0].call_id)
    assert await count(engine, QUEUED) == 0
    assert await count(engine, "SELECT count(*) FROM campaigns WHERE status = 'completed'") == 1


async def _followup(
    client: httpx.AsyncClient,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    org: Org,
) -> tuple[str, str]:
    """(contact, follow-up) of a finished campaign call."""
    c = await contact(client, org, mobile(1))
    await started(client, org)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    await play(app_engine, settings, org, provider.dialled[0].call_id)
    await run(
        engine,
        "INSERT INTO followup_tasks (id, organization_id, call_id, contact_id, kind, status, "
        "details, source) SELECT gen_random_uuid(), organization_id, id, contact_id, 'callback', "
        "'open', '', 'voice_agent' FROM calls",
    )
    r = await client.get(f"{API}/followups", headers=org.h)
    return c["id"], r.json()["items"][0]["id"]


async def test_callback_to_a_deleted_contact(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    contact_id, task = await _followup(client, engine, app_engine, settings, org)
    at = {"at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    r = await client.post(f"{API}/followups/{task}/callback", json=at, headers=org.h)
    assert r.status_code == 200, r.text
    await delete(client, org, contact_id)
    assert await count(engine, QUEUED) == 0  # the planned callback is cancelled
    r = await client.post(f"{API}/followups/{task}/callback", json=at, headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "contact_deleted"
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert provider.dialled == []


async def test_deleted_lead_is_not_called(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org, setup = await live_org(client, factory)
    for n in (1, 2):
        await client.post(hook_path(setup), json={"phone": mobile(n), "consent": True})
    leads = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()
    await delete(client, org, leads[0]["contact_id"])
    assert await count(engine, QUEUED) == 1
    await run(
        engine, "UPDATE contacts SET deleted_at = now() WHERE id = :i", i=leads[1]["contact_id"]
    )
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert provider.dialled == []
    # "Call now" on a held lead of a deleted contact.
    await run(engine, "UPDATE instant_leads SET status = 'held'")
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/leads/{leads[0]['id']}/call", headers=org.h
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "lead_not_callable"


# ---------- erasing a person ----------


async def test_erase_clears_everything_with_the_same_number(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    """Called, deleted, came back as a lead, then asks to be erased."""
    phone = mobile(1)
    org, setup = await live_org(client, factory)
    old = await contact(client, org, phone)
    await started(client, org)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    call_id = provider.dialled[0].call_id
    await play(app_engine, settings, org, call_id)
    await run(
        engine,
        "INSERT INTO call_transcript_segments (id, organization_id, call_id, seq, speaker, text) "
        "VALUES (gen_random_uuid(), :o, :c, 1, 'caller', 'My name is Ravi')",
        o=org.id,
        c=call_id,
    )
    await run(
        engine,
        "INSERT INTO followup_tasks (id, organization_id, call_id, contact_id, kind, status, "
        "details, source) VALUES (gen_random_uuid(), :o, :c, :p, 'callback', 'open', "
        "'Ravi asked for a call', 'voice_agent')",
        o=org.id,
        c=call_id,
        p=old["id"],
    )
    await delete(client, org, old["id"])
    # Another business knows the same person.
    other = await ready_org(client, factory)
    await contact(client, other, phone)
    await started(client, other)

    r = await client.post(
        hook_path(setup), json={"name": "Ravi", "phone": phone, "consent": True, "city": "Pune"}
    )
    assert r.status_code == 202, r.text
    lead = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()[0]
    assert lead["contact_id"] != old["id"]
    r = await client.post(f"{API}/contacts/{lead['contact_id']}/erase", headers=org.h)
    assert r.status_code == 204, r.text

    for table, column in (
        ("contacts", "phone_e164"),
        ("calls", "to_e164"),
        ("instant_leads", "phone_e164"),
    ):
        left = f"SELECT count(*) FROM {table} WHERE {column} = :p AND organization_id = :o"  # noqa: S608
        assert await count(engine, left, p=phone, o=org.id) == 0, table
    assert (
        await count(engine, "SELECT count(*) FROM call_transcript_segments WHERE text ~ 'Ravi'")
        == 0
    )
    assert await count(engine, "SELECT count(*) FROM followup_tasks WHERE details ~ 'Ravi'") == 0
    assert await count(engine, "SELECT count(*) FROM instant_leads WHERE name = 'Ravi'") == 0
    assert await count(engine, QUEUED + " AND organization_id = :o", o=org.id) == 0
    # The other business keeps its contact and its call.
    assert await count(engine, QUEUED + " AND to_e164 = :p", p=phone) == 1
    assert await count(engine, "SELECT count(*) FROM contacts WHERE phone_e164 = :p", p=phone) == 1


# ---------- a deleted agent ----------


async def _in_use(client: httpx.AsyncClient, org: Org, *words: str) -> None:
    r = await client.delete(f"{API}/agents/{org.agent_id}", headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "agent_in_use", r.text
    for w in words:
        assert w in r.json()["error"]["message"]


async def test_agent_in_use_by_a_campaign_is_not_deleted(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    c = await started(client, org, name="Diwali offers")
    await _in_use(client, org, "Diwali offers")
    await client.post(f"{API}/campaigns/{c['id']}/pause", headers=org.h)
    await _in_use(client, org, "Diwali offers")
    r = await client.post(f"{API}/campaigns/{c['id']}/stop", json={}, headers=org.h)
    assert r.status_code == 200, r.text
    later = await campaign(client, org, name="Next week")
    at = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    r = await client.post(
        f"{API}/campaigns/{later['id']}/schedule", json={"start_at": at}, headers=org.h
    )
    assert r.status_code == 202, r.text
    await _in_use(client, org, "Next week")
    await client.post(f"{API}/campaigns/{later['id']}/stop", json={}, headers=org.h)
    assert (await client.delete(f"{API}/agents/{org.agent_id}", headers=org.h)).status_code == 204


async def test_agent_with_live_leads_or_incoming_calls_is_not_deleted(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org, _ = await live_org(client, factory)
    r = await client.put(
        f"{API}/agents/{org.agent_id}/inbound",
        json={"phone_number_ids": [org.number_id]},
        headers=org.h,
    )
    assert r.status_code == 200, r.text
    await _in_use(client, org, "Take leads", "Incoming calls")


async def test_calls_of_a_deleted_agent_are_not_dialled(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    """Agents deleted before the refusal existed: every path ends at the check before the dial."""
    org, setup = await live_org(client, factory)
    _, task = await _followup(client, engine, app_engine, settings, org)
    draft = await campaign(client, org, name="Draft")
    await client.post(hook_path(setup), json={"phone": mobile(2), "consent": True})
    await contact(client, org, mobile(3))
    await started(client, org)
    assert await count(engine, QUEUED) >= 2
    await run(engine, "UPDATE agents SET deleted_at = now()")
    provider = FakeProvider()
    later = calling_hours() + timedelta(hours=1)
    for _ in range(3):  # a pass takes only as many calls as there are free lines
        await dispatch_once(deps(app_engine, settings, provider=provider, now=later))
    assert provider.dialled == [] and await count(engine, QUEUED) == 0
    # Neither a callback nor a waiting draft can start calls again.
    at = {"at": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    r = await client.post(f"{API}/followups/{task}/callback", json=at, headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "agent_deleted"
    r = await client.post(f"{API}/campaigns/{draft['id']}/start", headers=org.h)
    assert r.status_code == 422
    assert "agent_deleted" in [x["code"] for x in r.json()["error"]["details"]["reasons"]]


async def test_start_time_in_the_past_is_refused(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    c = await campaign(client, org)
    url = f"{API}/campaigns/{c['id']}/schedule"
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    r = await client.post(url, json={"start_at": past}, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "start_in_past"
    assert await count(engine, "SELECT count(*) FROM calls") == 0
    just_now = (datetime.now(UTC) - timedelta(seconds=30)).isoformat()
    r = await client.post(url, json={"start_at": just_now}, headers=org.h)
    assert r.status_code == 202, r.text


async def test_erase_by_phone_also_after_the_contact_was_deleted(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    gone, stays = await contact(client, org, mobile(1)), await contact(client, org, mobile(2))
    await started(client, org)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    for request in provider.dialled:
        await play(app_engine, settings, org, request.call_id)
    await delete(client, org, gone["id"])
    # A call of somebody else that has no contact must stay as it is.
    await run(engine, "UPDATE calls SET contact_id = NULL WHERE to_e164 = :p", p=mobile(2))

    url, body = f"{API}/contacts/erase-by-phone", {"phone": mobile(1)}
    manager = await as_role(factory, org, Role.MANAGER)
    assert (await client.post(url, json=body, headers=manager)).status_code == 403  # as erase
    other = await ready_org(client, factory)
    r = await client.post(url, json=body, headers=other.h)
    assert r.json() == {"found": False}  # another business holds nothing, and erases nothing
    held = "SELECT count(*) FROM {} WHERE {} = :p"
    calls, people = held.format("calls", "to_e164"), held.format("contacts", "phone_e164")
    assert await count(engine, calls, p=mobile(1)) == await count(engine, people, p=mobile(1)) == 1

    r = await client.post(url, json=body, headers=org.h)
    assert r.status_code == 200 and r.json() == {"found": True}
    assert await count(engine, calls, p=mobile(1)) == await count(engine, people, p=mobile(1)) == 0
    assert await count(engine, calls, p=mobile(2)) == await count(engine, people, p=mobile(2)) == 1
    listed = (await client.get(f"{API}/suppressions", headers=org.h)).json()["items"]
    assert [(s["phone_e164"], s["reason"]) for s in listed] == [(mobile(1), "erasure")]
    audit = "SELECT count(*) FROM audit_logs WHERE action = 'contact.erased' AND entity_id = :i"
    assert await count(engine, audit, i=gone["id"]) == 1
    assert (await client.get(f"{API}/contacts/{stays['id']}", headers=org.h)).status_code == 200


async def test_the_start_question_names_people_rung_today(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    await started(client, org)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    await play(app_engine, settings, org, provider.dialled[0].call_id)
    again = await campaign(client, org)
    url = f"{API}/campaigns/{again['id']}/preflight"
    r = (await client.get(url, headers=org.h)).json()
    assert (r["will_call"], r["called_last_day"]) == (1, 1), r["blocked"]
    await run(engine, "UPDATE calls SET dispatched_at = now() - interval '2 days'")
    assert (await client.get(url, headers=org.h)).json()["called_last_day"] == 0
