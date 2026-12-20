"""App connectors: Google Calendar, WhatsApp, Slack and HubSpot, against fake vendor servers."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.analysis.models import CallAnalysis
from app.modules.integrations import google_calendar, google_sheets, whatsapp
from app.modules.integrations.events import emit
from app.modules.integrations.slack import text_for
from app.modules.members.roles import Role
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, as_role, ready_org
from app.tests.test_billing_integrations import _deliver_due, _no_secrets, add_call
from app.tests.test_calendar import CAL, day, opened
from app.tests.test_voice_internal import (  # noqa: F401  (fixtures)
    live_call,
    provider,
    svc,
    vapp,
    vclient,
    vsettings,
)

pytestmark = pytest.mark.usefixtures("clean")
INT = f"{API}/integrations"
SLACK_URL = "https://hooks.slack.com/services/T0001/B0001/abcDEF123"
TOKEN = "EAAG-secret-token-0123456789"
PHONE = "+919800000001"  # add_call's customer

Answer = Callable[[httpx.Request], httpx.Response]


class Vendor:
    """Records every request; answers with `answer`."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        raw = request.content.decode()
        try:
            body: Any = json.loads(raw) if raw else None
        except ValueError:
            body = raw
        self.calls.append((request.method, str(request.url).split("?", maxsplit=1)[0], body))
        return self.answer(request)

    def sent(self, method: str, part: str) -> list[Any]:
        return [b for m, u, b in self.calls if m == method and part in u]


@asynccontextmanager
async def vendor(app: FastAPI, answer: Answer) -> AsyncIterator[tuple[Vendor, httpx.AsyncClient]]:
    v = Vendor(answer)
    async with httpx.AsyncClient(transport=httpx.MockTransport(v)) as http:
        app.state.outbound_http = http
        try:
            yield v, http
        finally:
            app.state.outbound_http = None


async def fire(app_engine: AsyncEngine, org: Org, event: str, **refs: Any) -> int:
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        n = await emit(s, org.id, event, {k: str(v) for k, v in refs.items()})
        await s.commit()
    return n


async def log_of(client: httpx.AsyncClient, org: Org) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = (
        await client.get(f"{API}/webhooks/deliveries", headers=org.h)
    ).json()["items"]
    return items


async def add_analysis(engine: AsyncEngine, org: Org, call_id: uuid.UUID, summary: str) -> None:
    async with create_sessionmaker(engine)() as s:
        s.add(
            CallAnalysis(
                organization_id=org.id,
                call_id=call_id,
                status="done",
                source="llm",
                outcome="interested",
                buying_intent="high",
                summary=summary,
                result={},
                attempts=1,
                input_tokens=0,
                output_tokens=0,
            )
        )
        await s.commit()


# ---------- Slack ----------


async def test_slack_connect_post_and_disconnect(
    client: httpx.AsyncClient, app: FastAPI, factory: Factory, engine: AsyncEngine,
    app_engine: AsyncEngine, settings: ApiSettings,
) -> None:  # fmt: skip
    org = await ready_org(client, factory)
    async with vendor(app, lambda _: httpx.Response(200, text="ok")) as (slack, http):
        manager = await as_role(factory, org, Role.MANAGER)
        body = {"webhook_url": SLACK_URL}
        assert (
            await client.post(f"{INT}/slack/connect", json=body, headers=manager)
        ).status_code == 403
        for bad in ("https://evil.example/services/T/B/x", f"{SLACK_URL}/../../x", "http://x"):
            r = await client.post(f"{INT}/slack/connect", json={"webhook_url": bad}, headers=org.h)
            assert r.status_code == 422
        assert slack.calls == []
        r = await client.post(f"{INT}/slack/connect", json=body, headers=org.h)
        assert r.status_code == 200 and r.json()["status"] == "connected", r.text
        _no_secrets(r.text, "abcDEF123")

        call_id = await add_call(engine, org, ended=datetime.now(UTC), billed=30, duration=30)
        await add_analysis(engine, org, call_id, "Wants <!channel> a visit & price")
        assert await fire(app_engine, org, "lead.interested", call_id=call_id) == 1
        assert await fire(app_engine, org, "lead.interested", call_id=call_id) == 1
        assert await fire(app_engine, org, "call.missed", call_id=call_id) == 0  # not chosen
        now = datetime.now(UTC)
        assert await _deliver_due(app_engine, settings, http, now) == ["succeeded"] * 2
        posts = slack.sent("POST", "hooks.slack.com")
        assert len(posts) == 2  # hello, and the lead once
        msg = posts[1]["text"]
        assert "*Interested lead*" in msg and f"/calls/{call_id}|" in msg
        assert "Wants &lt;!channel&gt; a visit &amp; price" in msg
        assert "+91******0001" in msg and PHONE not in msg
        reasons = {d["last_error"] for d in await log_of(client, org)}
        assert reasons == {None, "Not sent: Already posted for this call."}

        r = await client.patch(
            f"{INT}/slack",
            json={"events": ["call.missed"], "include_phone": True},
            headers=org.h,
        )
        assert r.json()["events"] == ["call.missed"] and r.json()["include_phone"] is True

        slack.answer = lambda _: httpx.Response(404, text="no_service")
        await fire(app_engine, org, "call.missed", call_id=call_id)
        assert await _deliver_due(app_engine, settings, http, datetime.now(UTC)) == ["failed"]
        listed = {i["kind"]: i for i in (await client.get(INT, headers=org.h)).json()}
        assert (
            listed["slack"]["status"] == "error"
            and "Connect Slack" in listed["slack"]["last_error"]
        )
        r = await client.delete(f"{INT}/slack", headers=org.h)
        assert r.json()["status"] == "disconnected"
        assert await fire(app_engine, org, "call.missed", call_id=call_id) == 0


def test_slack_text_shows_a_booking() -> None:
    data = {
        "name": "Sita",
        "phone": PHONE,
        "when": "Monday 5 January, 11:00 AM",
        "status": "booked",
    }
    out = text_for(
        {"type": "appointment.booked", "data": data}, include_phone=True, web_base_url="https://w"
    )
    assert out.splitlines() == [
        "*New booking*", f"Sita · {PHONE}", "When: Monday 5 January, 11:00 AM (booked)",
    ]  # fmt: skip


# ---------- HubSpot ----------


async def test_hubspot_adds_person_and_note_once(
    client: httpx.AsyncClient, app: FastAPI, factory: Factory, engine: AsyncEngine,
    app_engine: AsyncEngine, settings: ApiSettings,
) -> None:  # fmt: skip
    org = await ready_org(client, factory)
    known: list[dict[str, Any]] = []

    def answer(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer pat-na1-secret-key"
        if req.url.path.endswith("/search"):
            return httpx.Response(200, json={"results": known})
        return httpx.Response(200 if req.method == "GET" else 201, json={"id": "301"})

    async with vendor(app, lambda _: httpx.Response(403, json={})) as (hub, http):
        body = {"access_token": "pat-na1-secret-key"}
        r = await client.post(f"{INT}/hubspot/connect", json=body, headers=org.h)
        assert r.status_code == 422 and "scopes" in r.json()["error"]["message"]
        hub.answer = answer
        r = await client.post(f"{INT}/hubspot/connect", json=body, headers=org.h)
        assert r.status_code == 200, r.text
        _no_secrets(r.text, "secret-key")

        # Someone else whose number only looks alike is not used: a new person is added.
        known.append({"id": "9", "properties": {"phone": "+91 98000 00002"}})
        now = datetime.now(UTC)
        first = await add_call(engine, org, ended=now, billed=30, duration=30)
        await add_analysis(engine, org, first, "Asked <b>price</b>")
        unanswered = await add_call(engine, org, ended=now, billed=None, status="no_answer")
        for cid in (first, first, unanswered):
            await fire(app_engine, org, "call.analyzed", call_id=cid)
        assert (
            await _deliver_due(app_engine, settings, http, datetime.now(UTC)) == ["succeeded"] * 3
        )
        added = hub.sent("POST", "/contacts")
        assert [b for b in added if "limit" not in b] == [
            {"properties": {"firstname": PHONE, "phone": PHONE}}
        ]
        (note,) = hub.sent("POST", "/notes")
        assert "Asked &lt;b&gt;price&lt;/b&gt;" in note["properties"]["hs_note_body"]
        assert note["associations"][0]["to"] == {"id": "301"}

        # Known under another way of writing the number: no new person.
        known[:] = [{"id": "77", "properties": {"mobilephone": "098000 00001"}}]
        second = await add_call(engine, org, ended=now, billed=30, duration=30)
        await fire(app_engine, org, "call.analyzed", call_id=second)
        assert await _deliver_due(app_engine, settings, http, datetime.now(UTC)) == ["succeeded"]
        assert hub.sent("POST", "/notes")[1]["associations"][0]["to"] == {"id": "77"}


# ---------- WhatsApp ----------

TEMPLATES = [
    {
        "name": "missed_call", "language": "en", "status": "APPROVED", "category": "UTILITY",
        "components": [{"type": "BODY", "text": "Hi {{1}}, {{2}} tried to call. {{3}}"}],
    },
    {
        "name": "plain", "language": "te", "status": "APPROVED", "category": "UTILITY",
        "components": [{"type": "BODY", "text": "Thank you"}, {"type": "FOOTER", "text": "x"}],
    },
    {"name": "waiting", "language": "en", "status": "PENDING", "components": []},
    {
        "name": "with_pdf", "language": "en", "status": "APPROVED",
        "components": [{"type": "HEADER", "format": "DOCUMENT"}, {"type": "BODY", "text": "Hi"}],
    },
]  # fmt: skip


def meta(req: httpx.Request) -> httpx.Response:
    path = req.url.path
    if path.endswith("/message_templates"):
        return httpx.Response(200, json={"data": TEMPLATES, "paging": {}})
    if path.endswith("/messages"):
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})
    return httpx.Response(
        200,
        json={"display_phone_number": "+91 90000 11111", "verified_name": "Greenleaf", "id": "1"},
    )


def off() -> dict[str, Any]:
    return {"enabled": False, "template": "", "language": "", "params": []}


def messages(**on: dict[str, Any]) -> dict[str, Any]:
    all_ = {k: off() for k in whatsapp.MESSAGE_EVENTS}
    return {"messages": {**all_, **on}, "team_number": "9811112222", "opt_in_confirmed": True}


async def connect_whatsapp(client: httpx.AsyncClient, org: Org) -> None:
    body = {"phone_number_id": "1234567890", "waba_id": "9876543210", "access_token": TOKEN}
    r = await client.post(f"{INT}/whatsapp/connect", json=body, headers=org.h)
    assert r.status_code == 200, r.text
    _no_secrets(r.text, TOKEN)
    assert r.json()["whatsapp"]["phone_number"] == "+91 90000 11111" and r.json()["events"] == []


MISSED = {
    "enabled": True, "template": "missed_call", "language": "en",
    "params": ["customer_name", "business_name", "text:Call us\n back"],
}  # fmt: skip
PLAIN = {"enabled": True, "template": "plain", "language": "te", "params": []}


async def test_whatsapp_settings_are_checked(
    client: httpx.AsyncClient, app: FastAPI, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    async with vendor(app, meta) as (wa, _):
        url = f"{INT}/whatsapp/messages"
        r = await client.put(url, json=messages(), headers=org.h)
        assert r.status_code == 409  # not connected
        await connect_whatsapp(client, org)
        listed = (await client.get(f"{INT}/whatsapp/templates", headers=org.h)).json()
        assert [(t["name"], t["blanks"]) for t in listed] == [("missed_call", 3), ("plain", 0)]

        bad: list[dict[str, Any]] = [
            {**messages(missed=MISSED), "opt_in_confirmed": False},
            messages(missed={**MISSED, "params": ["customer_name"]}),
            messages(missed={**MISSED, "params": ["customer_name", "summary", "text:x"]}),
            messages(missed={**MISSED, "params": ["customer_name", "business_name", "text: "]}),
            messages(missed={**MISSED, "template": "with_pdf"}),
            {**messages(team=PLAIN), "team_number": ""},
            {**messages(), "team_number": "12"},
        ]
        for body in bad:
            r = await client.put(url, json=body, headers=org.h)
            assert r.status_code == 422, body
        r = await client.put(url, json=messages(missed=MISSED, team=PLAIN), headers=org.h)
        assert r.status_code == 200, r.text
        assert r.json()["events"] == ["call.missed", "lead.interested"]
        assert r.json()["whatsapp"]["team_number"] == "+919811112222"

        r = await client.post(f"{INT}/whatsapp/test", json={"message": "missed"}, headers=org.h)
        assert r.status_code == 204, r.text
        (msg,) = wa.sent("POST", "/messages")
        assert msg["to"] == "+919811112222" and msg["template"]["language"] == {"code": "en"}
        assert [p["text"] for p in msg["template"]["components"][0]["parameters"]] == [
            "Anita", "Your business", "Call us back",
        ]  # fmt: skip


async def test_whatsapp_missed_call_limits_and_errors(  # noqa: PLR0915
    client: httpx.AsyncClient, app: FastAPI, factory: Factory, engine: AsyncEngine,
    app_engine: AsyncEngine, settings: ApiSettings,
) -> None:  # fmt: skip
    org = await ready_org(client, factory)
    async with vendor(app, meta) as (wa, http):
        await connect_whatsapp(client, org)
        body = messages(missed=MISSED, team=PLAIN)
        assert (
            await client.put(f"{INT}/whatsapp/messages", json=body, headers=org.h)
        ).status_code == 200

        async def missed(test: bool = False) -> tuple[str, str | None]:
            cid = await add_call(
                engine, org, ended=datetime.now(UTC), billed=None, status="no_answer"
            )
            if test:
                async with engine.begin() as conn:
                    await conn.execute(
                        text("UPDATE calls SET idempotency_key = 'test:' || id WHERE id = :c"),
                        {"c": cid},
                    )
            await fire(app_engine, org, "call.missed", call_id=cid)
            (status,) = await _deliver_due(app_engine, settings, http, datetime.now(UTC))
            return status, (await log_of(client, org))[0]["last_error"]

        def answered(status: int, code: int) -> None:
            wa.answer = lambda _: httpx.Response(status, json={"error": {"code": code}})

        assert (await missed(test=True))[1] == "Not sent: A test call."
        answered(400, 131026)
        status, why = await missed()
        assert status == "failed" and "may not be on WhatsApp" in (why or "")

        def lost(_: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("no answer")

        wa.answer = lost  # it may have been sent: never again by itself
        assert (await missed())[0] == "failed"

        wa.answer = meta
        sent = len(wa.sent("POST", "/messages"))
        assert await missed() == ("succeeded", None)
        assert "last 24 hours" in ((await missed())[1] or "")
        assert len(wa.sent("POST", "/messages")) == sent + 1
        assert wa.sent("POST", "/messages")[-1]["to"] == PHONE

        # The do-not-call list wins.
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM delivery_queue"))
            await conn.execute(text("DELETE FROM outbound_deliveries"))
        r = await client.post(
            f"{API}/suppressions", json={"phone": PHONE, "reason": "manual"}, headers=org.h
        )
        assert r.status_code in (200, 201), r.text
        assert "do-not-call" in ((await missed())[1] or "")

        # The team still hears about the lead, and an expired token shows on the card.
        cid = await add_call(engine, org, ended=datetime.now(UTC), billed=30, duration=30)
        await fire(app_engine, org, "lead.interested", call_id=cid)
        assert await _deliver_due(app_engine, settings, http, datetime.now(UTC)) == ["succeeded"]
        assert wa.sent("POST", "/messages")[-1]["to"] == "+919811112222"
        answered(401, 190)
        cid = await add_call(engine, org, ended=datetime.now(UTC), billed=30, duration=30)
        await fire(app_engine, org, "lead.interested", call_id=cid)
        assert await _deliver_due(app_engine, settings, http, datetime.now(UTC)) == ["failed"]
        listed = {i["kind"]: i for i in (await client.get(INT, headers=org.h)).json()}
        assert listed["whatsapp"]["status"] == "error"

        # Retried for at most an hour.
        answered(429, 130429)
        cid = await add_call(engine, org, ended=datetime.now(UTC), billed=30, duration=30)
        await fire(app_engine, org, "lead.interested", call_id=cid)
        now = datetime.now(UTC)
        assert await _deliver_due(app_engine, settings, http, now) == ["retrying"]
        wa.answer = meta
        late = now + timedelta(hours=2)
        assert await _deliver_due(app_engine, settings, http, late) == ["failed"]


async def test_whatsapp_during_a_call(
    vclient: httpx.AsyncClient,  # noqa: F811
    vapp: FastAPI,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    """The agent's own tools: details once per call; a booking, and again only when moved."""
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    await opened(vclient, org.h)
    h = svc(vsettings, org.id, call_id)
    tools = f"/internal/v1/calls/{call_id}/tools"
    async with vendor(vapp, meta) as (wa, http):
        await connect_whatsapp(vclient, org)
        details = {**MISSED, "params": ["request", "business_name", "customer_name"]}
        booked = {**MISSED, "params": ["when", "business_name", "customer_name"]}
        body = messages(details=details, appointment=booked)
        r = await vclient.put(f"{INT}/whatsapp/messages", json=body, headers=org.h)
        assert r.status_code == 200, r.text

        async def run(tool: str, args: dict[str, Any]) -> list[str]:
            """Uses the tool; returns the first blank of each message sent."""
            before = len(wa.sent("POST", "/messages"))
            r = await vclient.post(f"{tools}/{tool}", json=args, headers=h)
            assert r.status_code == 200, r.text
            await _deliver_due(app_engine, vsettings, http, datetime.now(UTC))
            return [
                m["template"]["components"][0]["parameters"][0]["text"]
                for m in wa.sent("POST", "/messages")[before:]
            ]

        assert await run("send-information", {"details": "price list"}) == ["price list"]
        assert await run("send-information", {"details": "price list"}) == []
        async with engine.connect() as conn:
            notes = (await conn.execute(text("SELECT notes FROM followup_tasks"))).scalars().all()
        assert sorted(notes) == ["", "Details sent on WhatsApp."]

        slot = {"date": day(1), "time": "11:00", "name": "Sita"}
        (when,) = await run("book-slot", slot)
        assert when.endswith("11:00 AM")
        assert await run("book-slot", slot) == []  # the same request again
        assert await run("book-slot", {**slot, "details": "Bring papers"}) == []  # not moved
        (when,) = await run("book-slot", {**slot, "time": "11:30"})
        assert when.endswith("11:30 AM")


# ---------- Google Calendar ----------


async def test_google_calendar_follows_the_booking(
    client: httpx.AsyncClient, app: FastAPI, factory: Factory, app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:  # fmt: skip
    org = await ready_org(client, factory)
    await opened(client, org.h)
    granted = {"scope": "openid email"}
    broken = {"how": "keys"}
    stored: set[str] = set()

    def google(req: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        url = str(req.url)
        if url.startswith(google_sheets.TOKEN_URL):
            if broken.get("how") == "keys":
                return httpx.Response(401, json={"error": "invalid_client"})
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29",
                    "refresh_token": "1//r",
                    "expires_in": 3600,
                    **granted,
                },
            )
        if url.startswith(google_sheets.USERINFO_URL):
            return httpx.Response(200, json={"email": "sales@example.com"})
        if broken.get("how") == "api":
            return httpx.Response(403, json={"error": {"status": "SERVICE_DISABLED"}})
        if url == google_calendar.EVENTS_URL:
            stored.add(json.loads(req.content)["id"])
            return httpx.Response(200, json={})
        eid = url.rsplit("/", 1)[-1]
        if eid not in stored:
            return httpx.Response(404)
        if req.method == "DELETE":
            stored.remove(eid)
            return httpx.Response(204)
        return httpx.Response(200, json={})

    async with vendor(app, google) as (g, http):

        async def connect() -> str:
            r = await client.post(
                f"{INT}/google-calendar/connect",
                json={"client_id": "1-a.apps.googleusercontent.com", "client_secret": "shh"},
                headers={**org.h, "Origin": settings.cors_origin_list[0]},
            )
            q = parse_qs(urlsplit(r.json()["authorize_url"]).query)
            assert q["scope"] == [google_calendar.SCOPES]
            back = await client.get(
                f"{INT}/google-sheets/callback", params={"state": q["state"][0], "code": "c"}
            )
            return str(back.headers["location"])

        assert (await connect()).endswith("?error=keys")  # a wrong secret
        broken["how"] = "api"
        assert (await connect()).endswith("?error=google")  # the box was not ticked
        granted["scope"] += " " + google_calendar.SCOPE
        assert (await connect()).endswith("?error=api")  # the Calendar API is off
        broken.clear()
        assert (
            await connect()
            == f"{settings.cors_origin_list[0]}/integrations?connected=google_calendar"
        )

        async def deliver() -> list[str]:
            return await _deliver_due(app_engine, settings, http, datetime.now(UTC))

        new = {"date": day(1), "time": "10:00", "name": "Sita", "phone": "9800000001"}
        r = await client.post(f"{CAL}/appointments", json=new, headers=org.h)
        assert r.status_code == 201, r.text
        booking = r.json()["id"]
        assert await deliver() == ["succeeded"]
        (made,) = g.sent("POST", "/events")
        assert made["id"] == google_calendar.event_id(booking) and made["summary"] == "Sita"
        assert made["start"] == {
            "dateTime": f"{day(1)}T10:00:00+05:30", "timeZone": "Asia/Kolkata",
        }  # fmt: skip

        url = f"{CAL}/appointments/{booking}"
        assert (await client.patch(url, json={"time": "11:00"}, headers=org.h)).status_code == 200
        assert await deliver() == ["succeeded"]
        assert g.sent("PATCH", "/events/")[-1]["start"]["dateTime"].endswith("11:00:00+05:30")
        assert len(g.sent("POST", "/events")) == 1  # moved, not made again

        await client.patch(url, json={"status": "cancelled"}, headers=org.h)
        assert await deliver() == ["succeeded"] and stored == set()

        # Blocked time is not a booking.
        block = {"date": day(2), "time": "10:00", "kind": "blocked"}
        assert (
            await client.post(f"{CAL}/appointments", json=block, headers=org.h)
        ).status_code == 201
        assert await deliver() == []
