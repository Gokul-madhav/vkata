"""Phase 8: call history, analytics (exact numbers from fixture rows), follow-ups and
callbacks, the live campaign WebSocket."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.main import create_app
from app.modules.analysis.models import CallAnalysis
from app.modules.calls.models import Call
from app.modules.campaigns.dispatcher import handle_provider_event
from app.modules.campaigns.live import CHANNEL
from app.modules.conversations.models import FollowUpTask, TurnMetric
from app.modules.members.roles import Role
from app.tests import test_voice_internal as vi
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, as_role, campaign, contact, ready_org
from app.tests.test_voice_internal import live_call, svc

pytestmark = pytest.mark.usefixtures("clean")
provider = vi.provider
vsettings = vi.vsettings
vapp = vi.vapp
vclient = vi.vclient

# 10:00 IST on 1 and 2 Dec 2026 (the org's time zone is Asia/Kolkata).
DAY1 = datetime(2026, 12, 1, 4, 30, tzinfo=UTC)
DAY2 = datetime(2026, 12, 2, 4, 30, tzinfo=UTC)


async def _version_id(engine: AsyncEngine, agent_id: str) -> uuid.UUID:
    async with engine.connect() as conn:
        return uuid.UUID(
            str(
                (
                    await conn.execute(
                        text("SELECT id FROM agent_versions WHERE agent_id = :a"), {"a": agent_id}
                    )
                ).scalar_one()
            )
        )


async def fixture_calls(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> tuple[Org, dict[str, Any], list[uuid.UUID]]:
    """Six calls with known values:

    | # | day | status | ans | dur | billed | cost | intent | sentiment | sat | outcome | turns |
    | 0 | 1 | completed | yes | 60 | 60 | 0.50 | high | positive | 90 | interested | 800, 1200 |
    | 1 | 1 | completed | yes | 30 | 30 | 0.25 | low | negative | 20 | not_interested | 1000 |
    | 2 | 1 | no_answer | no | - | - | - | - | - | - | no_answer | - |
    | 3 | 2 | busy | no | - | - | - | - | - | - | busy | - |
    | 4 | 2 | completed | yes | 90 | 120 | 0.75 | high | neutral | 60 | meeting_scheduled | 1400 |
    | 5 | 2 | failed | no | - | - | - | - | - | - | failed | - |
    Calls 0-2 belong to the campaign; 3-5 are test calls (no campaign).
    """
    org = await ready_org(client, factory)
    camp = await campaign(client, org)
    version = await _version_id(engine, org.agent_id)
    rows = [
        (DAY1, "completed", 60, 60, "0.50", ("high", "positive", 90, "interested"), [800, 1200]),
        (DAY1, "completed", 30, 30, "0.25", ("low", "negative", 20, "not_interested"), [1000]),
        (DAY1, "no_answer", None, None, None, (None, None, None, "no_answer"), []),
        (DAY2, "busy", None, None, None, (None, None, None, "busy"), []),
        (DAY2, "completed", 90, 120, "0.75", ("high", "neutral", 60, "meeting_scheduled"), [1400]),
        (DAY2, "failed", None, None, None, (None, None, None, "failed"), []),
    ]
    ids = []
    async with create_sessionmaker(engine)() as s:
        for i, (day, status, dur, billed, cost, (intent, sent, sat, outcome), turns) in enumerate(
            rows
        ):
            cid = uuid.uuid4()
            ids.append(cid)
            answered = dur is not None
            s.add(
                Call(
                    id=cid,
                    organization_id=org.id,
                    campaign_id=uuid.UUID(camp["id"]) if i < 3 else None,
                    agent_version_id=version,
                    provider="fake",
                    to_e164=f"+91980000000{i}",
                    status=status,
                    outcome=status,
                    idempotency_key=f"fx:{cid}",
                    queued_at=day,
                    dispatched_at=day,
                    answered_at=day + timedelta(seconds=5) if answered else None,
                    ended_at=day + timedelta(seconds=(dur or 0) + 5),
                    duration_s=dur,
                    billed_duration_s=billed,
                    cost_amount=Decimal(cost) if cost else None,
                    cost_currency="INR" if cost else None,
                )
            )
            await s.flush()
            s.add(
                CallAnalysis(
                    organization_id=org.id,
                    call_id=cid,
                    status="done",
                    source="llm" if answered else "telephony",
                    result={},
                    outcome=outcome,
                    buying_intent=intent,
                    sentiment=sent,
                    satisfaction_score=sat,
                    input_tokens=0,
                    output_tokens=0,
                    attempts=1,
                )
            )
            for n, ms in enumerate([500, *turns]):  # turn 0 (the opening) is excluded
                s.add(TurnMetric(organization_id=org.id, call_id=cid, turn_no=n, total_ms=ms))
        now = datetime.now(UTC)
        s.add_all(
            [
                FollowUpTask(
                    organization_id=org.id,
                    call_id=ids[0],
                    kind="callback",
                    details="",
                    due_at=now - timedelta(hours=1),
                ),
                FollowUpTask(organization_id=org.id, call_id=ids[4], kind="book_slot", details=""),
                FollowUpTask(
                    organization_id=org.id,
                    call_id=ids[1],
                    kind="callback",
                    details="",
                    status="done",
                ),
            ]
        )
        await s.commit()
    return org, camp, ids


async def test_a_silent_call_is_no_conversation_and_both_pages_show_one_answer_rate(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, _, ids = await fixture_calls(client, factory, engine)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE call_analytics SET outcome = 'no_speech' WHERE call_id = :c"),
            {"c": ids[0]},
        )
        # Somebody rang the business: answered, but not a call we dialled.
        await conn.execute(
            text("UPDATE calls SET direction = 'inbound', dispatched_at = NULL WHERE id = :c"),
            {"c": ids[4]},
        )
    a = (await client.get(f"{API}/analytics/summary", headers=org.h)).json()
    v = (await client.get(f"{API}/calls/views", headers=org.h)).json()
    assert a["totals"]["answered"] == v["answered"] == 3
    assert a["totals"]["successful"] == 2  # the silent one is not a conversation
    assert a["totals"]["answer_rate"] == v["answer_rate"] == 0.4  # 2 of the 5 we dialled
    assert a["outcomes"]["no_speech"] == 1
    assert sum(p["successful"] for p in a["trend"]["points"]) == 2
    r = await client.get(f"{API}/calls", params={"outcome": "no_speech"}, headers=org.h)
    assert [c["id"] for c in r.json()["items"]] == [str(ids[0])]


async def test_analytics_numbers_match_the_fixture_exactly(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, camp, _ = await fixture_calls(client, factory, engine)
    a = (await client.get(f"{API}/analytics/summary", headers=org.h)).json()
    assert a["totals"] == {
        "calls": 6,
        "dialled": 6,
        "answered": 3,
        "successful": 3,
        "failed": 1,
        "no_answer": 1,
        "busy": 1,
        "answer_rate": 0.5,
        "success_rate": 0.5,
        "avg_duration_s": 60.0,
        "total_minutes": 3.5,  # 60 + 30 + 120 billed seconds
    }
    assert a["intent"] == {"high": 2, "low": 1}
    assert a["sentiment"] == {"positive": 1, "negative": 1, "neutral": 1}
    assert a["outcomes"] == {
        "interested": 1,
        "not_interested": 1,
        "no_answer": 1,
        "busy": 1,
        "meeting_scheduled": 1,
        "failed": 1,
    }
    assert a["satisfaction"]["average"] == 56.7
    assert [b["calls"] for b in a["satisfaction"]["buckets"]] == [0, 1, 0, 1, 1]
    # Turns 800, 1200, 1000, 1400 (openings excluded): p50 1100, p95 1370 (linear).
    assert a["latency"] == {"p50_ms": 1100, "p95_ms": 1370, "turns": 4}
    assert a["cost"] == {
        "total": "1.50000",
        "per_call": "0.50000",
        "calls_with_cost": 3,
        "currencies": ["INR"],
    }
    assert a["trend"]["points"] == [
        {"period": "2026-12-01", "calls": 3, "answered": 2, "successful": 2},
        {"period": "2026-12-02", "calls": 3, "answered": 1, "successful": 1},
    ]
    by_campaign = {g["name"]: g for g in a["by_campaign"]}
    assert by_campaign[camp["name"]]["calls"] == 3
    assert by_campaign[camp["name"]]["positive"] == 1
    assert by_campaign["No campaign (test calls)"]["calls"] == 3
    assert [(g["calls"], g["answered"], g["positive"]) for g in a["by_agent"]] == [(6, 3, 2)]
    assert a["followups"]["open"] == 2
    assert a["followups"]["overdue"] == 1
    assert a["followups"]["unassigned"] == 2

    # Filters: intent, date range, campaign.
    hi = (await client.get(f"{API}/analytics/summary?intent=high", headers=org.h)).json()
    assert (hi["totals"]["calls"], hi["totals"]["total_minutes"]) == (2, 3.0)
    d2 = (
        await client.get(
            f"{API}/analytics/summary?date_from=2026-12-02&date_to=2026-12-02", headers=org.h
        )
    ).json()
    assert d2["totals"]["calls"] == 3
    c = (
        await client.get(f"{API}/analytics/summary?campaign_id={camp['id']}", headers=org.h)
    ).json()
    assert c["totals"]["calls"] == 3
    weekly = (await client.get(f"{API}/analytics/summary?bucket=week", headers=org.h)).json()
    assert [p["calls"] for p in weekly["trend"]["points"]] == [6]

    # Another organization sees none of it.
    other = await ready_org(client, factory)
    empty = (await client.get(f"{API}/analytics/summary", headers=other.h)).json()
    assert empty["totals"]["calls"] == 0 and empty["followups"]["open"] == 0


async def test_call_history_filters_sorts_and_pages(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, camp, ids = await fixture_calls(client, factory, engine)
    r = (await client.get(f"{API}/calls?page_size=4", headers=org.h)).json()
    assert (r["total"], len(r["items"]), r["page"]) == (6, 4, 1)
    r2 = (await client.get(f"{API}/calls?page_size=4&page=2", headers=org.h)).json()
    assert len(r2["items"]) == 2
    assert {i["id"] for i in r["items"]} | {i["id"] for i in r2["items"]} == {str(i) for i in ids}

    hi = (await client.get(f"{API}/calls?intent=high&sort=duration", headers=org.h)).json()
    assert [i["duration_s"] for i in hi["items"]] == [60, 90]
    assert hi["items"][0]["buying_intent"] == "high"
    assert hi["items"][0]["campaign_name"] == camp["name"]
    assert hi["items"][0]["agent_name"] == "Asha"
    assert (await client.get(f"{API}/calls?outcome=busy", headers=org.h)).json()["total"] == 1
    assert (await client.get(f"{API}/calls?status=completed", headers=org.h)).json()["total"] == 3
    assert (await client.get(f"{API}/calls?q=0003", headers=org.h)).json()["total"] == 1
    bad = await client.get(f"{API}/calls?sort=password", headers=org.h)
    assert bad.status_code == 422

    # A queued call waits for its turn: it is not live.
    async with engine.begin() as conn:
        for call_id, status in ((ids[0], "queued"), (ids[1], "ringing")):
            await conn.execute(
                text("UPDATE calls SET status = :s WHERE id = :i"), {"s": status, "i": call_id}
            )
    live = (await client.get(f"{API}/calls?view=live", headers=org.h)).json()
    assert [i["id"] for i in live["items"]] == [str(ids[1])]

    detail = (await client.get(f"{API}/calls/{ids[0]}", headers=org.h)).json()
    assert detail["campaign"]["name"] == camp["name"]
    assert (detail["agent"]["name"], detail["agent"]["version_no"]) == ("Asha", 1)


async def test_followups_assign_and_permissions(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, _, _ = await fixture_calls(client, factory, engine)
    page = (await client.get(f"{API}/followups", headers=org.h)).json()
    assert page["total"] == 2  # open only by default
    overdue = (await client.get(f"{API}/followups?due=overdue", headers=org.h)).json()
    assert overdue["total"] == 1
    task = overdue["items"][0]
    assert task["to_masked"].endswith("0000")
    assert task["phone"].endswith("0000") and "*" not in task["phone"]  # to call them back

    agent_h = await as_role(factory, org, Role.AGENT)
    me = (await client.get(f"{API}/auth/me", headers=agent_h)).json()
    me_id = me.get("id") or me["user"]["id"]
    url = f"{API}/followups/{task['id']}"
    r = await client.patch(
        url,
        json={"assigned_to": me_id, "priority": "high", "notes": "call after 6"},
        headers=agent_h,
    )
    assert r.status_code == 200, r.text
    assert (r.json()["assignee_name"], r.json()["priority"]) is not None
    assert r.json()["priority"] == "high"
    mine = (await client.get(f"{API}/followups?assigned=me", headers=agent_h)).json()
    assert [i["id"] for i in mine["items"]] == [task["id"]]

    stranger = await ready_org(client, factory)
    r = await client.patch(url, json={"status": "done"}, headers=stranger.h)
    assert r.status_code == 404  # another org's task doesn't exist for them
    r = await client.patch(url, json={"assigned_to": str(uuid.uuid4())}, headers=org.h)
    assert r.json()["error"]["code"] == "not_a_member"
    viewer = await as_role(factory, org, Role.VIEWER)
    assert (await client.patch(url, json={"status": "done"}, headers=viewer)).status_code == 403
    seen = (await client.get(f"{API}/followups", headers=viewer)).json()["items"]
    assert all(i["phone"] is None for i in seen)  # a viewer makes no calls
    r = await client.post(
        f"{url}/callback", json={"at": datetime.now(UTC).isoformat()}, headers=org.h
    )
    # The fixture call has a campaign but no campaign contact: not an automatic callback.
    assert r.json()["error"]["code"] == "callback_needs_campaign"


async def test_a_followup_is_added_by_hand_from_a_call_and_a_contact(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, _, ids = await fixture_calls(client, factory, engine)
    person = await contact(client, org, "+919876512345")
    url, agent = f"{API}/followups", await as_role(factory, org, Role.AGENT)
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    body = {"contact_id": person["id"], "details": " Send the price list ", "due_at": due}
    r = await client.post(url, json=body, headers=agent)
    assert r.status_code == 201, r.text
    f = r.json()
    assert (f["kind"], f["status"], f["details"], f["source"]) == (
        "callback", "open", "Send the price list", "manual",
    )  # fmt: skip
    assert f["phone"] == "+919876512345" and f["due_at"] and f["call_id"] is None
    r = await client.post(
        url, json={"call_id": str(ids[0]), "kind": "send_information"}, headers=agent
    )
    assert r.status_code == 201 and r.json()["call_id"] == str(ids[0]) and r.json()["phone"]
    listed = (await client.get(url, headers=org.h)).json()
    assert listed["total"] == 4

    viewer = await as_role(factory, org, Role.VIEWER)
    assert (await client.post(url, json=body, headers=viewer)).status_code == 403
    assert (await client.post(url, json={"details": "x"}, headers=agent)).status_code == 422
    other = await ready_org(client, factory)
    assert (await client.post(url, json=body, headers=other.h)).status_code == 404
    r = await client.post(url, json={"call_id": str(ids[0])}, headers=other.h)
    assert r.status_code == 404


async def test_callback_goes_back_through_the_campaign_dispatcher(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    r = await vclient.post(
        f"/internal/v1/calls/{call_id}/tools/send-information",
        json={"details": "brochure"},
        headers=h,
    )
    assert r.status_code in (200, 201), r.text
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        await handle_provider_event(s, call_id, "completed", vsettings)
        await s.commit()
    task = (await vclient.get(f"{API}/followups", headers=org.h)).json()["items"][0]
    at = datetime.now(UTC) + timedelta(days=1)
    r = await vclient.post(
        f"{API}/followups/{task['id']}/callback", json={"at": at.isoformat()}, headers=org.h
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["callback_status"] == "queued"
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT c.status, c.attempt_no, cc.status, cc.next_attempt_at, k.status "
                    "FROM calls c JOIN campaign_contacts cc ON cc.id = c.campaign_contact_id "
                    "JOIN campaigns k ON k.id = c.campaign_id WHERE c.id = :c"
                ),
                {"c": body["callback_call_id"]},
            )
        ).one()
    assert (row[0], row[1], row[2], row[4]) == ("queued", 2, "queued", "running")
    assert abs((row[3] - at).total_seconds()) < 1
    # Moving it keeps the same call; a past time is refused; agents can't schedule.
    later = at + timedelta(hours=2)
    r = await vclient.post(
        f"{API}/followups/{task['id']}/callback", json={"at": later.isoformat()}, headers=org.h
    )
    assert r.json()["callback_call_id"] == body["callback_call_id"]
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    r = await vclient.post(
        f"{API}/followups/{task['id']}/callback", json={"at": past}, headers=org.h
    )
    assert r.json()["error"]["code"] == "invalid_time"
    agent_h = await as_role(factory, org, Role.AGENT)
    r = await vclient.post(
        f"{API}/followups/{task['id']}/callback", json={"at": later.isoformat()}, headers=agent_h
    )
    assert r.status_code == 403


async def test_a_committed_transition_is_published_and_a_rolled_back_one_is_not(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        campaign_id = (await s.get(Call, call_id)).campaign_id  # type: ignore[union-attr]
    redis = Redis.from_url(vsettings.redis_url)
    pubsub = redis.pubsub()
    await pubsub.subscribe(CHANNEL.format(campaign_id))
    await pubsub.get_message(timeout=1)  # the subscribe confirmation

    async def next_message() -> dict[str, Any] | None:
        msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
        return json.loads(msg["data"]) if msg else None

    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        await handle_provider_event(s, call_id, "completed", vsettings)
        await s.rollback()
    assert await next_message() is None
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        await handle_provider_event(s, call_id, "completed", vsettings)
        await s.commit()
    assert await next_message() == {"campaign_id": str(campaign_id)}
    await pubsub.aclose()
    await redis.aclose()


async def test_live_websocket_needs_a_ticket_for_that_campaign(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    other = await ready_org(vclient, factory)
    theirs = await campaign(vclient, other)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        campaign_id = (await s.get(Call, call_id)).campaign_id  # type: ignore[union-attr]

    async def ticket(cid: Any, headers: dict[str, str]) -> httpx.Response:
        return await vclient.post(f"{API}/campaigns/{cid}/live-ticket", headers=headers)

    assert (await ticket(theirs["id"], org.h)).status_code == 404  # not your campaign
    viewer = await as_role(factory, org, Role.VIEWER)
    good = (await ticket(campaign_id, viewer)).json()["ticket"]
    swapped = (await ticket(campaign_id, org.h)).json()["ticket"]

    def run() -> list[Any]:
        seen: list[Any] = []
        app = create_app(vsettings)
        with TestClient(app) as tc:
            path = f"/api/v1/ws/campaigns/{campaign_id}?ticket={good}"
            with tc.websocket_connect(path, headers={"origin": "http://localhost:5173"}) as ws:
                snap = ws.receive_json()
                seen.append(
                    (snap["type"], snap["counts"]["in_progress"] + snap["counts"]["ringing"])
                )
            for path, origin in (
                (f"/api/v1/ws/campaigns/{campaign_id}?ticket={good}", None),  # reused
                (f"/api/v1/ws/campaigns/{campaign_id}?ticket=nope", None),
                (f"/api/v1/ws/campaigns/{theirs['id']}?ticket={swapped}", None),  # other org
                (f"/api/v1/ws/campaigns/{campaign_id}?ticket={swapped}", "https://evil.test"),
            ):
                headers = {"origin": origin} if origin else {}
                with tc.websocket_connect(path, headers=headers) as ws:
                    try:
                        ws.receive_json()
                        seen.append("data")
                    except WebSocketDisconnect as e:
                        seen.append(e.code)
        return seen

    assert await asyncio.to_thread(run) == [("snapshot", 1), 4401, 4401, 4403, 4403]
