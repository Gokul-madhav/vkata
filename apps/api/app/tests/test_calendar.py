"""The booking calendar: free slots, bookings by hand and by the voice agent, no double-booking."""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.security import encode_token
from app.core.settings import ApiSettings
from app.modules.members.roles import Role
from app.tests.conftest import Factory, MemoryEmailSender
from app.tests.phase4 import API, IST, as_role, ready_org
from app.tests.test_voice_internal import (  # noqa: F401  (fixtures)
    live_call,
    provider,
    svc,
    vapp,
    vclient,
    vsettings,
)

pytestmark = pytest.mark.usefixtures("clean")
CAL = f"{API}/calendar"
# Open every day, so the tests don't depend on the weekday they run on.
OPEN: dict[str, Any] = {
    "agent_booking": True,
    "hours": [{"open": True, "start": "10:00", "end": "12:00"}] * 7,
    "slot_minutes": 30,
    "capacity": 1,
    "notice_minutes": 60,
    "max_days_ahead": 30,
}


def day(n: int) -> str:
    return (datetime.now(IST).date() + timedelta(days=n)).isoformat()


async def opened(client: httpx.AsyncClient, h: dict[str, str], **over: Any) -> None:
    r = await client.put(f"{CAL}/settings", json={**OPEN, **over}, headers=h)
    assert r.status_code == 200, r.text


async def times(client: httpx.AsyncClient, h: dict[str, str], d: str) -> list[str]:
    r = await client.get(f"{CAL}/slots", params={"day": d}, headers=h)
    assert r.status_code == 200, r.text
    out: list[str] = r.json()["times"]
    return out


async def test_manual_bookings_blocks_and_moves(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    await opened(client, org.h)
    d = day(2)
    assert await times(client, org.h, d) == ["10:00", "10:30", "11:00", "11:30"]

    body = {"date": d, "time": "10:30", "name": "Ravi", "phone": "98480 22338"}
    r = await client.post(f"{CAL}/appointments", json=body, headers=org.h)
    assert r.status_code == 201, r.text
    a = r.json()
    assert (a["time"], a["minutes"], a["phone"]) == ("10:30", 30, "+919848022338")
    assert (a["source"], a["status"]) == ("manual", "booked")
    again = await client.post(f"{CAL}/appointments", json=body, headers=org.h)
    assert again.status_code == 409 and again.json()["error"]["code"] == "slot_taken"
    assert await times(client, org.h, d) == ["10:00", "11:00", "11:30"]

    block = {"kind": "blocked", "date": d, "time": "11:00", "minutes": 60}
    assert (await client.post(f"{CAL}/appointments", json=block, headers=org.h)).status_code == 201
    assert await times(client, org.h, d) == ["10:00"]

    url = f"{CAL}/appointments/{a['id']}"
    r = await client.patch(url, json={"time": "11:30"}, headers=org.h)
    assert r.status_code == 409
    r = await client.patch(url, json={"time": "10:00", "notes": "Bring papers"}, headers=org.h)
    assert r.status_code == 200 and r.json()["time"] == "10:00"
    assert await times(client, org.h, d) == ["10:30"]
    assert (await client.patch(url, json={"status": "cancelled"}, headers=org.h)).status_code == 200
    assert await times(client, org.h, d) == ["10:00", "10:30"]

    r = await client.get(CAL, params={"from": d, "to": d}, headers=org.h)
    assert [(i["kind"], i["status"]) for i in r.json()["items"]] == [
        ("appointment", "cancelled"),
        ("blocked", "booked"),
    ]


async def test_bad_input_roles_and_other_businesses(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    good = {"date": day(1), "time": "10:00", "name": "Ravi"}
    for bad in ({"name": ""}, {"date": day(-1)}, {"time": "25:00"}, {"phone": "12"}):
        r = await client.post(f"{CAL}/appointments", json={**good, **bad}, headers=org.h)
        assert r.status_code == 422, (bad, r.text)
    closing_first = [{"open": True, "start": "12:00", "end": "10:00"}] * 7
    r = await client.put(f"{CAL}/settings", json={**OPEN, "hours": closing_first}, headers=org.h)
    assert r.status_code == 422

    viewer, agent = (
        await as_role(factory, org, Role.VIEWER),
        await as_role(factory, org, Role.AGENT),
    )
    r = await client.post(f"{CAL}/appointments", json=good, headers=viewer)
    assert r.status_code == 403
    r = await client.post(f"{CAL}/appointments", json=good, headers=agent)
    assert r.status_code == 201, r.text
    assert (await client.put(f"{CAL}/settings", json=OPEN, headers=agent)).status_code == 403

    other = await ready_org(client, factory)
    seen = await client.get(CAL, params={"from": day(0), "to": day(5)}, headers=other.h)
    assert seen.json()["items"] == []
    url = f"{CAL}/appointments/{r.json()['id']}"
    assert (await client.patch(url, json={"notes": "x"}, headers=other.h)).status_code == 404


async def test_two_people_cannot_take_the_same_slot_at_once(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    await opened(client, org.h, capacity=2)
    body = {"date": day(1), "time": "11:00", "name": "Ravi"}
    got = await asyncio.gather(
        *[client.post(f"{CAL}/appointments", json=body, headers=org.h) for _ in range(5)]
    )
    assert sorted(r.status_code for r in got) == [201, 201, 409, 409, 409]


async def test_the_agent_checks_books_and_moves_on_a_call(
    vclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, token = await live_call(vclient, factory, app_engine, vsettings)
    await opened(vclient, org.h)
    opened_call = await vclient.post("/internal/v1/voice-sessions", json={"token": token})
    assert f"({day(0)})" in opened_call.json()["agent"]["system_prompt"]
    assert opened_call.json()["agent"]["config"]["providers"]["llm"]["provider"] == "anthropic"
    h = svc(vsettings, org.id, call_id)
    tools = f"/internal/v1/calls/{call_id}/tools"

    # A booking made by hand a moment ago is already gone from what the agent sees.
    mine = {"date": day(1), "time": "10:00", "name": "Walk-in"}
    r = await vclient.post(f"{CAL}/appointments", json=mine, headers=org.h)
    assert r.status_code == 201, r.text
    r = await vclient.post(f"{tools}/check-slots", json={"date": day(1)}, headers=h)
    assert r.status_code == 200, r.text
    assert [d["times"] for d in r.json()["days"]] == [["10:30", "11:00", "11:30"]]
    r = await vclient.post(f"{tools}/check-slots", json={}, headers=h)
    assert len(r.json()["days"]) == 3

    async def book(time: str, **over: Any) -> dict[str, Any]:
        body = {"date": day(1), "time": time, "name": "Sita", "details": "Site visit", **over}
        r = await vclient.post(f"{tools}/book-slot", json=body, headers=h)
        assert r.status_code == 200, r.text
        out: dict[str, Any] = r.json()
        return out

    taken = await book("10:00")
    assert not taken["booked"] and taken["free"][0]["times"] == ["10:30", "11:00", "11:30"]
    assert not (await book("19:00"))["booked"]  # closed
    first = await book("11:00")
    assert first["booked"] and first["when"].endswith("11:00 AM")
    assert (await book("11:00"))["appointment_id"] == first["appointment_id"]  # a retry
    moved = await book("11:30", name="")
    assert moved["appointment_id"] == first["appointment_id"]

    r = await vclient.get(CAL, params={"from": day(1), "to": day(1)}, headers=org.h)
    ours = [i for i in r.json()["items"] if i["source"] == "voice_agent"]
    assert len(ours) == 1
    assert (ours[0]["time"], ours[0]["name"], ours[0]["details"]) == ("11:30", "Sita", "Site visit")
    assert ours[0]["call_id"] == str(call_id) and ours[0]["phone"].startswith("+91")
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert detail["followups"] == []  # booked: no task for a person
    assert detail["appointments"][0]["time"] == "11:30"

    # Erasing the contact removes who it was and frees the slot.
    r = await vclient.post(f"{API}/contacts/{ours[0]['contact_id']}/erase", headers=org.h)
    assert r.status_code == 204, r.text
    r = await vclient.get(CAL, params={"from": day(1), "to": day(1)}, headers=org.h)
    gone = next(i for i in r.json()["items"] if i["source"] == "voice_agent")
    assert (gone["name"], gone["phone"], gone["status"]) == ("[erased]", None, "cancelled")


async def test_agent_booking_switched_off_leaves_a_request(
    vclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    await opened(vclient, org.h, agent_booking=False)
    h = svc(vsettings, org.id, call_id)
    tools = f"/internal/v1/calls/{call_id}/tools"
    r = await vclient.post(f"{tools}/check-slots", json={}, headers=h)
    assert r.json()["agent_booking"] is False and r.json()["days"] == []
    r = await vclient.post(f"{tools}/book-slot", json={"date": day(1), "time": "10:00"}, headers=h)
    assert r.json()["booked"] is False and uuid.UUID(r.json()["followup_id"])
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert [(f["kind"], f["requested_time"]) for f in detail["followups"]] == [
        ("book_slot", f"{day(1)} 10:00")
    ]


async def test_browser_test_sees_free_times(
    client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    org = await ready_org(client, factory)
    await opened(client, org.h)
    h = svc(settings, org.id, None)
    r = await client.post("/internal/v1/calendar/test-slots", json={"date": day(1)}, headers=h)
    assert r.status_code == 200 and r.json()["days"][0]["times"][0] == "10:00"
    r = await client.post("/internal/v1/calendar/test-slots", json={"date": day(1)})
    assert r.status_code == 401


async def link(client: httpx.AsyncClient, h: dict[str, str], **body: Any) -> str:
    r = await client.put(f"{CAL}/link", json={"enabled": True, **body}, headers=h)
    assert r.status_code == 200, r.text
    return "/book/" + str(r.json()["url"]).rsplit("/book/", 1)[1]


async def test_customer_books_from_the_link(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    await opened(client, org.h)
    assert (await client.get(f"{CAL}/link", headers=org.h)).json() == {
        "enabled": False,
        "url": None,
    }
    page = await link(client, org.h)
    d = day(2)

    r = await client.get(page, params={"day": d})
    assert r.status_code == 200 and "10:30 AM" in r.text
    assert "script-src" not in r.headers["content-security-policy"]
    assert "default-src 'none'" in r.headers["content-security-policy"]
    r = await client.get(page, params={"day": d, "time": "10:30"})
    assert 'name="phone"' in r.text

    form = {"day": d, "time": "10:30", "name": "<b>Sita</b>", "phone": "98480 22338"}
    r = await client.post(page, data={**form, "phone": "12"})
    assert r.status_code == 422 and "&lt;b&gt;Sita" in r.text and "<b>Sita" not in r.text
    assert "This number has 2 digits." in r.text
    assert (await client.post(page, data={**form, "name": ""})).status_code == 422
    for bad in ({"day": "x"}, {"day": day(-1)}, {"day": day(80)}, {"time": "10:17"}, {"time": ""}):
        r = await client.post(page, data={**form, **bad})
        assert r.status_code == 409 and "took" not in r.text, bad  # nobody took a closed time
    assert "Thank you" in (await client.post(page, data={**form, "website": "x"})).text
    assert await times(client, org.h, d) == ["10:00", "10:30", "11:00", "11:30"]

    for _ in range(2):  # a double tap books once
        r = await client.post(page, data=form)
        assert r.status_code == 200 and "10:30 AM" in r.text, r.text
        assert "For questions, contact" in r.text and "Address" not in r.text  # nothing entered
    r = await client.post(page, data={**form, "phone": "98480 22339"})
    assert r.status_code == 409 and "That time is not free" in r.text
    items = (await client.get(CAL, params={"from": d, "to": d}, headers=org.h)).json()["items"]
    assert [(i["source"], i["phone"], i["time"]) for i in items] == [
        ("booking_page", "+919848022338", "10:30")
    ]
    r = await client.get(page, params={"day": d})
    assert "10:30 AM" not in r.text and "Sita" not in r.text  # who booked is never shown

    for t in ("10:00", "11:00"):
        assert (await client.post(page, data={**form, "time": t})).status_code == 200
    r = await client.post(page, data={**form, "time": "11:30"})  # a fourth upcoming booking
    assert r.status_code == 409 and "several bookings" in r.text


async def test_the_business_gets_one_email_per_online_booking(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender
) -> None:
    org = await ready_org(client, factory)
    manager, _ = await factory.user_in(org.id, Role.MANAGER)
    viewer, _ = await factory.user_in(org.id, Role.VIEWER)
    await opened(client, org.h)
    page = await link(client, org.h)
    outbox.sent.clear()
    form = {"day": day(2), "time": "10:30", "name": "Sita\r\nRao", "phone": "98480 22338"}
    for _ in range(2):  # a double tap: one booking, one email each
        assert (await client.post(page, data=form)).status_code == 200
    to = [m.to for m in outbox.sent]
    assert len(to) == len(set(to)) == 2 and manager.email in to and viewer.email not in to
    m = outbox.sent[0]
    assert "10:30 AM" in m.subject and "\n" not in m.subject and "Sita Rao booked online" in m.text
    assert "22338" not in m.text and m.text.count("/calendar") == 1

    outbox.sent.clear()
    await opened(client, org.h, email_bookings=False)
    assert (await client.post(page, data={**form, "time": "11:00"})).status_code == 200
    assert outbox.sent == []


async def test_customer_cancels_the_own_booking(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender, app: FastAPI
) -> None:
    org = await ready_org(client, factory)
    await opened(client, org.h)
    page = await link(client, org.h)
    d = day(2)
    form = {"day": d, "time": "10:30", "name": "Sita Rao", "phone": "98480 22338"}

    def private(text: str) -> str:
        found = re.search(r'href="(/book/cancel/[^"]+)"', text)
        return found[1] if found else ""

    mine = private((await client.post(page, data=form)).text)
    assert mine and private((await client.post(page, data=form)).text)  # a double tap keeps it
    # Knowing the number and the time is not enough to get somebody's link.
    r = await client.post(page, data={**form, "name": "Someone"})
    assert r.status_code == 200 and "Cancel this booking" not in r.text
    outbox.sent.clear()

    # Opening the link only asks. The time stays taken.
    r = await client.get(mine)
    assert r.status_code == 200 and "Yes, cancel it" in r.text and "10:30 AM" in r.text
    assert "cancel this booking and book again" in r.text and "Sita" not in r.text
    assert "10:30" not in await times(client, org.h, d) and outbox.sent == []

    # It works also after the business replaced its booking address; twice is harmless.
    await link(client, org.h, new_address=True)
    for _ in range(2):
        r = await client.post(mine)
        assert r.status_code == 200 and "is cancelled" in r.text
    assert "10:30" in await times(client, org.h, d)
    (item,) = (await client.get(CAL, params={"from": d, "to": d}, headers=org.h)).json()["items"]
    assert item["status"] == "cancelled" and "Cancelled by the customer" in item["notes"]
    assert outbox.sent and all("cancelled" in m.subject for m in outbox.sent)
    assert len({m.to for m in outbox.sent}) == len(outbox.sent)

    # A wrong link, another kind of token and a booking that started say the same, and nothing more.
    settings = app.state.settings
    wrong = encode_token(settings, "verify_email", uuid.UUID(item["id"]), timedelta(hours=1))
    late = encode_token(
        settings, "cancel_booking", uuid.UUID(item["id"]), timedelta(hours=-1), {"org": str(org.id)}
    )
    for bad in (mine[:-4] + "AAAA", f"/book/cancel/{wrong}", f"/book/cancel/{late}"):
        for r in (await client.get(bad), await client.post(bad)):
            assert r.status_code == 404 and "Nothing to cancel here" in r.text
            assert "Sita" not in r.text and "10:30" not in r.text

    app.state.settings = settings.model_copy(update={"rate_booking_ip": "1/60"})
    assert 429 in [(await client.post(mine)).status_code for _ in range(2)]


async def test_booking_emails_stop_at_the_daily_limit(
    client: httpx.AsyncClient, factory: Factory, outbox: MemoryEmailSender, app: FastAPI
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"rate_booking_mail": "1/60"})
    org = await ready_org(client, factory)
    await opened(client, org.h)
    page = await link(client, org.h)
    outbox.sent.clear()
    form = {"day": day(2), "name": "Sita", "phone": "98480 22338"}
    for t in ("10:00", "10:30"):  # both are booked, one is announced
        assert (await client.post(page, data={**form, "time": t})).status_code == 200
    assert len(outbox.sent) == 1


async def test_the_booking_page_shows_the_phone_and_address_the_business_entered(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    await opened(
        client, org.h, public_phone=" 040 2345 6789 ", public_address="Road 2, <b>KPHB</b>"
    )
    page = await link(client, org.h)
    d = day(2)
    r = await client.get(page, params={"day": d})
    assert '<a href="tel:04023456789">040 2345 6789</a>' in r.text
    assert "Address: Road 2, &lt;b&gt;KPHB&lt;/b&gt;" in r.text
    form = {"day": d, "time": "10:30", "name": "Sita", "phone": "98480 22338"}
    r = await client.post(page, data=form)
    assert "Address: Road 2" in r.text and "on 040 2345 6789." in r.text

    bad = {**OPEN, "public_phone": "call me"}
    assert (await client.put(f"{CAL}/settings", json=bad, headers=org.h)).status_code == 422


async def test_booking_link_race_off_and_new_address(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    await opened(client, org.h)
    page = await link(client, org.h)
    form = {"day": day(1), "time": "11:00", "name": "Ravi"}
    both = await asyncio.gather(
        *(client.post(page, data={**form, "phone": f"984802233{n}"}) for n in (1, 2, 3))
    )
    assert sorted(r.status_code for r in both) == [200, 409, 409]

    assert await link(client, org.h) == page  # switching on again keeps the address
    new = await link(client, org.h, new_address=True)
    assert new != page and (await client.get(page)).status_code == 404
    assert (await client.get(new)).status_code == 200
    await client.put(f"{CAL}/link", json={"enabled": False}, headers=org.h)
    assert (await client.get(new)).status_code == 404
    assert (await client.post(new, data={**form, "phone": "9848022338"})).status_code == 404

    agent = await as_role(factory, org, Role.AGENT)
    assert (
        await client.put(f"{CAL}/link", json={"enabled": True}, headers=agent)
    ).status_code == 403
    other = await ready_org(client, factory)
    assert (await client.get(f"{CAL}/link", headers=other.h)).json()["url"] is None
    assert await link(client, other.h) != new
