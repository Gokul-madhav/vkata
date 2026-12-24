"""Instant leads: lead page / intake URL -> consent stored -> call queued a few minutes later,
calling-hours choices, the 2-credit page build, the AI page edit, and tenant isolation."""

from __future__ import annotations

import html
import re
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.modules.agent_builder.llm import FakeBuilder
from app.modules.campaigns.dispatcher import dispatch_once
from app.modules.instant import page as page_html
from app.modules.instant import service
from app.modules.telephony.fake import FakeProvider
from app.tests.conftest import Factory
from app.tests.phase4 import API, IST, Org, calling_hours, deps, mobile, ready_org
from app.tests.test_campaigns import play

pytestmark = pytest.mark.usefixtures("clean")

ALL_DAYS = [0, 1, 2, 3, 4, 5, 6]
PAGE: dict[str, Any] = {
    "business_name": "Sunrise Homes",
    "headline": "Homes near you <script>alert(1)</script>",
    "subheadline": "Leave your number and we'll call you.",
    "about": "We help families find a home.",
    "highlights": [{"title": "Trusted", "text": "Clear paperwork."}],
    "services": [{"title": "2BHK flats", "text": "In Whitefield."}],
    "faqs": [{"q": "Do you charge a fee?", "a": "Our team will explain on the call."}],
    "form_title": "Get a call back",
    "form_note": "We'll call you within a few minutes.",
    "button_label": "Call me",
    "question": {"label": "Budget", "options": ["Under 50 lakh", "50 lakh+"]},
    "location": "Bengaluru",
    "accent": "teal",
}


async def count(engine: AsyncEngine, sql: str, **params: Any) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text(sql), params)).scalar_one())


async def live_org(
    client: httpx.AsyncClient, factory: Factory, **over: Any
) -> tuple[Org, dict[str, Any]]:
    org = await ready_org(client, factory)
    body = {
        "source_mode": "own_site",
        "phone_number_id": org.number_id,
        "weekdays": ALL_DAYS,
        "window_start": "00:00",
        "window_end": "23:59",
    } | over
    r = await client.put(f"{API}/agents/{org.agent_id}/instant", json=body, headers=org.h)
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/live", json={"live": True}, headers=org.h
    )
    assert r.status_code == 200, r.text
    return org, r.json()


def hook_path(setup: dict[str, Any]) -> str:
    return f"{API}/leads/{setup['intake_key']}"


async def test_not_live_until_ready(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    r = await client.get(f"{API}/agents/{org.agent_id}/instant", headers=org.h)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["live"] is False and s["delay_s"] == 300 and s["after_hours"] == "call_later"
    codes = {b["code"] for b in s["blockers"]}
    assert {"source_missing", "number_missing"} <= codes
    assert s["page_url"].endswith(f"/p/{s['page_url'].rsplit('/', 1)[1]}")
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/live", json={"live": True}, headers=org.h
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "instant_not_ready"


async def test_lead_from_own_site_is_called_after_the_delay(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org, setup = await live_org(client, factory)
    assert setup["live"] and setup["blockers"] == []

    # No consent: refused, nothing stored.
    r = await client.post(hook_path(setup), json={"name": "Ravi", "phone": "9876543210"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "consent_missing"
    # Bad number.
    r = await client.post(hook_path(setup), json={"phone": "12345", "consent": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_phone"
    assert await count(engine, "SELECT count(*) FROM instant_leads") == 0

    before = datetime.now(UTC)
    phone = mobile(1)
    r = await client.post(
        hook_path(setup),
        json={"name": "Ravi", "phone": phone, "consent": "yes", "course": "MBA"},
    )
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "scheduled"

    leads = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()
    assert len(leads) == 1
    lead = leads[0]
    assert lead["fields"] == {"course": "MBA"} and lead["call_status"] == "queued"
    due = datetime.fromisoformat(lead["call_at"])
    if 9 <= datetime.now(IST).hour < 20:  # inside calling hours: just the 5-minute wait
        assert timedelta(minutes=4) < due - before < timedelta(minutes=6)
    else:  # at night: when calling hours open next
        assert due > before + timedelta(minutes=5)
    # The consent they gave is on record, for the gate.
    assert (
        await count(
            engine,
            "SELECT count(*) FROM contact_consent_records WHERE purpose = 'service' "
            "AND source = 'web_form' AND evidence_ref LIKE 'instant-lead:%'",
        )
        == 1
    )

    # The same person again while the call is planned: no second call.
    r = await client.post(hook_path(setup), json={"phone": phone, "consent": True})
    assert r.json()["status"] == "duplicate"
    assert await count(engine, "SELECT count(*) FROM calls") == 1

    # Not before the delay...
    stats = await dispatch_once(deps(app_engine, settings, now=datetime.now(UTC)))
    assert stats.dialled == 0
    # ...but after it, through the normal dispatcher and gate.
    stats = await dispatch_once(deps(app_engine, settings, now=due + timedelta(minutes=1)))
    assert stats.dialled == 1

    # The instant campaign is not in the campaign list and never completes on its own.
    listed = (await client.get(f"{API}/campaigns", headers=org.h)).json()["items"]
    assert listed == []
    assert (
        await count(
            engine, "SELECT count(*) FROM campaigns WHERE kind = 'instant' AND status = 'running'"
        )
        == 1
    )


async def test_form_post_without_json(client: httpx.AsyncClient, factory: Factory) -> None:
    _, setup = await live_org(client, factory)
    r = await client.post(
        hook_path(setup), data={"Mobile": mobile(2), "Full_Name": "Asha", "consent": "on"}
    )
    assert r.status_code == 202, r.text


async def test_unknown_key_and_paused(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    r = await client.post(f"{API}/leads/nope", json={"phone": mobile(3), "consent": True})
    assert r.status_code == 404
    org, setup = await live_org(client, factory)
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/live", json={"live": False}, headers=org.h
    )
    assert r.status_code == 200
    r = await client.post(hook_path(setup), json={"phone": mobile(3), "consent": True})
    assert r.json()["status"] == "waiting"  # saved, not called
    assert await count(engine, "SELECT count(*) FROM calls") == 0


@pytest.mark.parametrize(("choice", "status"), [("hold", "held"), ("skip", "skipped")])
async def test_outside_calling_days(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, choice: str, status: str
) -> None:
    far = (datetime.now(IST).weekday() + 3) % 7  # neither today nor tomorrow
    _, setup = await live_org(client, factory, weekdays=[far], after_hours=choice)
    r = await client.post(hook_path(setup), json={"phone": mobile(4), "consent": True})
    assert r.json()["status"] == status
    assert await count(engine, "SELECT count(*) FROM calls") == 0


async def test_call_later_waits_for_the_next_calling_day(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    far = (datetime.now(IST).weekday() + 3) % 7
    org, setup = await live_org(client, factory, weekdays=[far])
    r = await client.post(hook_path(setup), json={"phone": mobile(5), "consent": True})
    assert r.json()["status"] == "scheduled"
    lead = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()[0]
    assert datetime.fromisoformat(lead["call_at"]).astimezone(IST).weekday() == far


async def test_page_build_costs_two_credits_and_renders_safely(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, builder: FakeBuilder
) -> None:
    org = await ready_org(client, factory)
    used_before = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["used"]
    builder.replies.append(dict(PAGE))
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/page/build", json={"notes": ""}, headers=org.h
    )
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["source_mode"] == "page" and s["page"]["business_name"] == "Sunrise Homes"
    used_after = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["used"]
    assert used_after - used_before == 2
    assert (
        await count(engine, "SELECT count(*) FROM usage_records WHERE metric = 'credits_spent'")
        == 1
    )

    # Edit with AI: free.
    builder.replies.append(dict(PAGE, headline="Find your home in Bengaluru"))
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/page/edit",
        json={"request": "Make the headline about Bengaluru"},
        headers=org.h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["page"]["headline"] == "Find your home in Bengaluru"
    assert "Make the headline" in builder.requests[-1]["user"]
    used_edit = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["used"]
    assert used_edit == used_after

    # Public page: escaped, no script, strict CSP.
    await client.put(
        f"{API}/agents/{org.agent_id}/instant", json={"page": dict(PAGE)}, headers=org.h
    )
    slug = s["page_url"].rsplit("/", 1)[1]
    r = await client.get(f"/p/{slug}")
    assert r.status_code == 200
    assert "<script>" not in r.text and "&lt;script&gt;" in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert f'action="/p/{slug}/lead#form"' in r.text and "Under 50 lakh" in r.text


async def test_page_form_creates_a_lead(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, setup = await live_org(client, factory, source_mode="page")
    slug = setup["page_url"].rsplit("/", 1)[1]
    r = await client.post(f"/p/{slug}/lead", data={"name": "Asha", "phone": mobile(6)})
    assert r.status_code == 422 and "tick the box" in r.text
    r = await client.post(
        f"/p/{slug}/lead", data={"name": "Asha", "phone": "98765432101", "consent": "yes"}
    )
    assert r.status_code == 422 and "This number has 11 digits." in r.text
    r = await client.post(
        f"/p/{slug}/lead", data={"name": "Asha", "phone": mobile(6), "consent": "yes"}
    )
    assert r.status_code == 200 and "Thank you" in r.text
    leads = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()
    assert [(x["source"], x["status"]) for x in leads] == [("page", "scheduled")]
    # The bot trap: accepted politely, nothing stored.
    r = await client.post(
        f"/p/{slug}/lead",
        data={"phone": mobile(7), "consent": "yes", "website": "spam.example"},
    )
    assert r.status_code == 200
    assert await count(engine, "SELECT count(*) FROM instant_leads") == 1


def test_the_owners_note_never_disagrees_with_the_real_call_time() -> None:
    def note(own: str, call: str) -> str:
        body = page_html.render_page(
            {**PAGE, "form_note": own}, business="B", consent_text="I agree", call=call
        )
        return html.unescape(body.split('<p class="note">')[1].split("</p>")[0])

    later, own = "today after 10 AM", "Free, no obligation."
    for promise in (
        "We call you in a few minutes",
        "You'll get a call in 30 seconds!",
        "Our team will ring you soon.",
        "కొన్ని నిమిషాల్లో కాల్ చేస్తాం",
        "हम आपको तुरंत कॉल करेंगे।",
    ):
        assert note(promise, later) == "We'll call you today after 10 AM."
        assert note(promise, page_html.QUICK) == "We'll call you in a few minutes."
        assert note(promise, "") == "The team will see your details."  # nothing is promised
    assert note(f"We call you now. {own}", later) == f"{own} We'll call you today after 10 AM."
    assert note(own, page_html.QUICK) == own
    for wrong in ("One friendly call. No spam.", "Just one call, promise!"):  # we may try again
        assert note(f"{wrong} {own}", later) == f"{own} We'll call you today after 10 AM."
        assert note(wrong, page_html.QUICK) == "We'll call you in a few minutes."


def test_the_form_says_how_often_we_call_and_how_to_stop_it() -> None:
    def small(attempts: int) -> str:
        body = page_html.render_page(
            {**PAGE, "form_note": "One friendly call."}, business="B", consent_text="ok",
            attempts=attempts, privacy_url="https://app.example/privacy",
        )  # fmt: skip
        assert "One friendly call" not in body
        return html.unescape(body.split('<p class="secure">')[1].split("</p>")[0])

    assert "We call you once." in small(1)
    assert "3 calls at most" in small(3) and "To stop calls, say so on the call" in small(3)
    assert '<a href="https://app.example/privacy"' in small(3)


async def test_nobody_learns_from_the_form_that_a_number_is_on_the_do_not_call_list(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    """Somebody may type another person's number: the answer is the same as for any number, and
    says to everyone how a number gets off the list."""
    org, setup = await live_org(client, factory, source_mode="page")
    agent = org.agent_id
    path = f"/p/{setup['page_url'].rsplit('/', 1)[1]}/lead"
    r = await client.post(
        f"{API}/suppressions",
        json={"phone": mobile(1), "reason": "manual"},
        headers=org.h,
    )
    assert r.status_code < 300, r.text
    said = []
    for live, phone in (
        (True, mobile(1)),
        (True, mobile(3)),
        (False, mobile(1)),
        (False, mobile(2)),
    ):
        r = await client.post(
            f"{API}/agents/{agent}/instant/live", json={"live": live}, headers=org.h
        )
        assert r.status_code == 200, r.text
        r = await client.post(path, data={"name": "Ravi", "phone": phone, "consent": "yes"})
        assert r.status_code == 200
        said.append(r.text)
    said = [re.sub(r"\d+(:\d+)? [AP]M", "<time>", x) for x in said]  # a minute may pass between
    assert said[0] == said[1] and "call you" in said[0] and "asked for no more calls" in said[0]
    assert said[2] == said[3] and "Thanks. We have your details." in said[2]
    assert "touch" not in said[2] and "call you" not in said[2]
    leads = (await client.get(f"{API}/agents/{agent}/instant/leads", headers=org.h)).json()
    assert leads[-1]["reason"] == "This number asked not to be called."  # the business sees it


def test_only_times_inside_the_calling_hours_are_offered() -> None:
    def offer(start: str, end: str) -> list[str]:
        return page_html.best_times((time.fromisoformat(start), time.fromisoformat(end)))

    asap = "As soon as possible"
    assert offer("09:00", "21:00") == [asap, "Morning (9-12)", "Afternoon (12-4)", "Evening (4-8)"]
    assert offer("10:30", "18:00") == [
        asap,
        "Morning (10:30-12)",
        "Afternoon (12-4)",
        "Evening (4-6)",
    ]
    assert offer("12:00", "16:15") == [asap, "Afternoon (12-4)"]
    assert offer("18:00", "09:00") == [asap]
    for said in ("Evening (4-6)", "evening", " EVENING please"):
        assert page_html.chosen_slot(said) == (time(16), time(20))
    for said in ("", "As soon as possible", "Any time", "5 pm", "శుక్రవారం"):
        assert page_html.chosen_slot(said) is None


@pytest.mark.parametrize(
    ("asked", "at", "due"),
    [
        ("Evening (4-8)", "11:00", "0 16:00"),  # later today
        ("Morning (9-12)", "11:00", "0 11:05"),  # now is such a time: after the usual wait
        ("Morning (9-12)", "15:00", "1 09:00"),  # over for today
        ("Afternoon (12-4)", "22:00", "1 12:00"),
        ("Afternoon (12-4)", "15:58", "1 12:00"),  # the wait would end too late
        ("As soon as possible", "15:00", "0 15:05"),
        ("whenever", "15:00", "0 15:05"),
    ],
)
async def test_a_lead_is_called_in_the_chosen_part_of_the_day(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    asked: str,
    at: str,
    due: str,
) -> None:
    _, setup = await live_org(client, factory)
    day = calling_hours().astimezone(IST).date()

    def moment(days: int, clock: str) -> datetime:
        return datetime.combine(day + timedelta(days=days), time.fromisoformat(clock), IST)

    days, clock = due.split()
    async with create_sessionmaker(app_engine)() as s:
        row = await service.resolve(s, setup["intake_key"], "intake")
        assert row is not None
        lead = await service.intake(
            s, settings, row, source="webhook", name="Asha", phone=mobile(5), consent=True,
            consent_text="", fields={"best_time": asked}, now=moment(0, at).astimezone(UTC),
        )  # fmt: skip
        assert lead.status == "scheduled" and lead.call_at == moment(int(days), clock)


async def test_the_page_offers_its_times_and_the_thanks_say_the_real_one(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org, setup = await live_org(
        client, factory, source_mode="page", window_start="10:00", window_end="18:00"
    )
    r = await client.put(
        f"{API}/agents/{org.agent_id}/instant",
        json={"page": {**PAGE, "form_fields": ["best_time"]}},
        headers=org.h,
    )
    assert r.status_code == 200, r.text
    path = f"/p/{setup['page_url'].rsplit('/', 1)[1]}"
    page = (await client.get(path)).text
    offered = re.findall(
        r"<option[^>]*>([^<]+)</option>", page.split('name="best_time"')[1].split("</select>")[0]
    )
    assert offered == [
        "As soon as possible",
        "Morning (10-12)",
        "Afternoon (12-4)",
        "Evening (4-6)",
    ]
    data = {"name": "Asha", "phone": mobile(6), "consent": "yes", "best_time": "Evening (4-6)"}
    said = html.unescape((await client.post(f"{path}/lead", data=data)).text)
    lead = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()[0]
    call_at = datetime.fromisoformat(lead["call_at"])
    assert 16 <= call_at.astimezone(IST).hour < 18
    when = page_html.when_text(call_at, datetime.now(UTC))
    assert f"We'll call you {when}." in said


async def test_page_build_refused_without_credits(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, builder: FakeBuilder
) -> None:
    org = await ready_org(client, factory)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE subscriptions SET plan_id = p.id, status = 'trialing' "
                "FROM plans p WHERE p.code = 'trial' AND subscriptions.organization_id = :o"
            ),
            {"o": org.id},
        )
        limit = int(
            (
                await conn.execute(text("SELECT minutes_per_month FROM plans WHERE code='trial'"))
            ).scalar_one()
        )
        await conn.execute(
            text(
                "INSERT INTO usage_records (id, organization_id, metric, quantity, unit, source,"
                " usage_date) VALUES (:i, :o, 'credits_spent', :q, 'credits', 'test', :d)"
            ),
            {"i": uuid.uuid4(), "o": org.id, "q": limit - 1, "d": datetime.now(UTC).date()},
        )
    builder.replies.append(dict(PAGE))
    r = await client.post(f"{API}/agents/{org.agent_id}/instant/page/build", json={}, headers=org.h)
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_credits_exhausted"
    assert builder.requests == []  # the model was never asked


async def test_other_org_cannot_see_the_setup(client: httpx.AsyncClient, factory: Factory) -> None:
    org, _ = await live_org(client, factory)
    other = await ready_org(client, factory)
    r = await client.get(f"{API}/agents/{org.agent_id}/instant", headers=other.h)
    assert r.status_code == 404
    r = await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=other.h)
    assert r.status_code == 404


# ---------- audit fixes ----------


async def _lead_round(
    client: httpx.AsyncClient,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    org: Org,
    setup: dict[str, Any],
    phone: str,
    provider: FakeProvider,
    at: datetime,
) -> None:
    """One lead that is never answered: first call at `at` (inside calling hours, after the
    lead's due time whatever the wall clock says), then its one retry."""
    r = await client.post(hook_path(setup), json={"phone": phone, "consent": True})
    assert r.json()["status"] == "scheduled", r.text
    due = at
    n = len(provider.dialled)
    await dispatch_once(deps(app_engine, settings, provider=provider, now=due))
    assert len(provider.dialled) == n + 1
    await play(app_engine, settings, org, provider.dialled[-1].call_id, due)
    later = due + timedelta(minutes=31)
    await dispatch_once(deps(app_engine, settings, provider=provider, now=later))
    assert len(provider.dialled) == n + 2
    await play(app_engine, settings, org, provider.dialled[-1].call_id, later)


async def test_same_person_twice_gets_fresh_retries(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    """Retry keys carry the lead, so a second lead from the same number can be retried too."""
    org, setup = await live_org(client, factory, max_attempts=2)
    provider = FakeProvider()
    phone = mobile(8, 6)  # FakeProvider: no answer
    first = calling_hours()
    await _lead_round(client, app_engine, settings, org, setup, phone, provider, first)
    second = first + timedelta(hours=25)  # past the limit of 3 calls to a number a day
    await _lead_round(client, app_engine, settings, org, setup, phone, provider, second)
    async with engine.connect() as conn:
        keys = sorted((await conn.execute(text("SELECT idempotency_key FROM calls"))).scalars())
    assert len(keys) == 4 and len(set(keys)) == 4
    assert sum(k.endswith("#2") for k in keys) == 2
    # The instant campaign stays running after both rounds finish.
    assert (
        await count(
            engine, "SELECT count(*) FROM campaigns WHERE kind='instant' AND status='running'"
        )
        == 1
    )


async def test_instant_campaign_cannot_be_changed_from_campaigns(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org, setup = await live_org(client, factory)
    cid = setup["campaign_id"]
    for path in ("stop", "pause", "start", "duplicate"):
        body: dict[str, str] | None = {} if path == "stop" else None
        r = await client.post(f"{API}/campaigns/{cid}/{path}", json=body, headers=org.h)
        assert r.status_code == 409 and r.json()["error"]["code"] == "instant_campaign", path
    r = await client.delete(f"{API}/campaigns/{cid}", headers=org.h)
    assert r.status_code == 409


async def test_switch_off_cancels_waiting_calls_and_call_now(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, setup = await live_org(client, factory)
    r = await client.post(hook_path(setup), json={"phone": mobile(9), "consent": True})
    assert r.json()["status"] == "scheduled"
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/live", json={"live": False}, headers=org.h
    )
    assert r.status_code == 200
    lead = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()[0]
    assert lead["status"] == "held" and lead["call_status"] == "cancelled"
    # Not live: can't call yet, and the message says what to switch on.
    path = f"{API}/agents/{org.agent_id}/instant/leads/{lead['id']}/call"
    r = await client.post(path, headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "instant_not_live"
    assert "Take leads" in r.json()["error"]["message"]
    await client.post(
        f"{API}/agents/{org.agent_id}/instant/live", json={"live": True}, headers=org.h
    )
    r = await client.post(path, headers=org.h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "scheduled" and r.json()["call_status"] == "queued"
    r = await client.post(path, headers=org.h)
    assert r.status_code == 409  # already has a call
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 1


async def test_erasure_clears_the_lead(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, setup = await live_org(client, factory)
    r = await client.post(
        hook_path(setup),
        json={"name": "Ravi", "phone": mobile(10), "consent": True, "city": "Pune"},
    )
    lead = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()[0]
    r = await client.post(f"{API}/contacts/{lead['contact_id']}/erase", headers=org.h)
    assert r.status_code in (200, 202, 204), r.text
    lead = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()[0]
    assert lead["name"] == "" and lead["phone_e164"] is None and lead["fields"] == {}
    # The same number again: on the suppression list, so no call.
    r = await client.post(hook_path(setup), json={"phone": mobile(10), "consent": True})
    assert r.json()["status"] == "skipped"
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 0


async def test_lead_address_is_not_limited_per_ip(
    client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    """A CRM sends every lead from one server: more than the per-IP page limit must pass."""
    _, setup = await live_org(client, factory)
    per_ip = int(settings.rate_instant_ip.split("/")[0])
    for i in range(per_ip + 2):
        r = await client.post(hook_path(setup), json={"phone": mobile(100 + i), "consent": True})
        assert r.status_code == 202, (i, r.text)


async def test_oversized_and_deleted_agent(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, setup = await live_org(client, factory)
    r = await client.post(
        hook_path(setup),
        content=b'{"phone":"' + b"9" * 20_000 + b'"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413
    r = await client.post(hook_path(setup), json={"phone": mobile(12), "consent": True})
    assert r.json()["status"] == "scheduled"
    # Refused while it takes leads; switching that off cancels the waiting call.
    r = await client.delete(f"{API}/agents/{org.agent_id}", headers=org.h)
    assert r.status_code == 409 and "Take leads" in r.json()["error"]["message"]
    await client.post(
        f"{API}/agents/{org.agent_id}/instant/live", json={"live": False}, headers=org.h
    )
    r = await client.delete(f"{API}/agents/{org.agent_id}", headers=org.h)
    assert r.status_code in (200, 204), r.text
    # Its waiting call is cancelled and the campaign stopped.
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 0
    assert await count(engine, "SELECT count(*) FROM campaigns WHERE status = 'stopped'") == 1
    slug = setup["page_url"].rsplit("/", 1)[1]
    assert (await client.get(f"/p/{slug}")).status_code == 404
    r = await client.post(hook_path(setup), json={"phone": mobile(11), "consent": True})
    assert r.status_code == 404


# Structured outputs reject these keywords with HTTP 400 (seen live: "For 'array' type,
# property 'maxItems' is not supported"). Fake models in tests can't catch that.
UNSUPPORTED = {"maxItems", "maxLength", "minLength", "pattern", "maximum", "minimum", "format"}


def _bad_keys(node: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in UNSUPPORTED and not (k == "format" and isinstance(v, dict)):
                found.append(f"{path}/{k}")
            if k == "minItems" and v not in (0, 1):
                found.append(f"{path}/minItems={v}")
            found += _bad_keys(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found += _bad_keys(v, f"{path}[{i}]")
    return found


def test_model_schemas_use_only_supported_keywords() -> None:
    from app.modules.agent_builder import service as builder  # noqa: PLC0415
    from app.modules.analysis.schema import OUTPUT_SCHEMA  # noqa: PLC0415
    from app.modules.instant.page import SCHEMA  # noqa: PLC0415

    for name, schema in {
        "instant page": SCHEMA,
        "builder questions": builder.QUESTIONS_SCHEMA,
        "builder agent": builder.AGENT_SCHEMA,
        "builder assist": builder.ASSIST_SCHEMA,
        "call analysis": OUTPUT_SCHEMA,
    }.items():
        assert _bad_keys(schema) == [], name


def test_page_question_options_are_clipped() -> None:
    from app.modules.instant.page import clip_page  # noqa: PLC0415

    page = clip_page(
        {
            "business_name": "Rao Realty",
            "headline": "Homes near you",
            "question": {
                "label": "Budget?",
                "options": [f"Option {i} " + "x" * 90 for i in range(12)],
            },
        }
    )
    opts = page["question"]["options"]
    assert len(opts) == 8 and all(len(o) <= 60 for o in opts)


async def test_page_from_a_brief_with_chosen_look_and_fields(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    org, setup = await live_org(client, factory, source_mode="page")
    brief = {
        "business_name": "Sunrise Bakery",
        "what_you_do": "Birthday and wedding cakes, fresh to order. <b>Eggless</b> too.",
        "customers": "Families",
        "location": "Hyderabad",
        "strengths": "Designed with you",
        "offers": "Free delivery above Rs 1500",
        "style": "bold",
        "accent": "gold",
        "form_fields": ["best_time", "service", "email"],
        "ask_question": False,
    }
    # The model answers with other choices: the owner's choices win.
    builder.replies.append(dict(PAGE, style="minimal", accent="teal", form_fields=["budget"]))
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/page/build", json={"brief": brief}, headers=org.h
    )
    assert r.status_code == 200, r.text
    page = r.json()["page"]
    assert (page["style"], page["accent"]) == ("bold", "gold")
    assert page["form_fields"] == ["best_time", "service", "email"]
    assert page["question"] is None and page["business_name"] == "Sunrise Bakery"
    assert page["brief"]["what_you_do"].startswith("Birthday")  # kept for a rebuild
    sent = builder.requests[-1]["user"]
    assert "Free delivery above Rs 1500" in sent and "Families" in sent

    # Wrong choices are refused.
    bad = dict(brief, form_fields=["password"])
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/page/build", json={"brief": bad}, headers=org.h
    )
    assert r.status_code == 422

    # The page shows the chosen fields, escaped.
    slug = setup["page_url"].rsplit("/", 1)[1]
    html_ = (await client.get(f"/p/{slug}")).text
    assert 'name="best_time"' in html_ and 'name="email"' in html_ and 'name="service"' in html_
    assert 'name="budget"' not in html_ and 'name="question"' not in html_
    assert "<script>" not in html_ and "&lt;script&gt;" in html_

    # A lead's answers arrive under readable names.
    r = await client.post(
        f"/p/{slug}/lead",
        data={
            "name": "Asha",
            "phone": mobile(8),
            "consent": "yes",
            "best_time": "Evening (4-8)",
            "email": "asha@example.com",
            "service": "",
        },
    )
    assert r.status_code == 200, r.text
    leads = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()
    assert leads[0]["fields"] == {"Best time to call": "Evening (4-8)", "Email": "asha@example.com"}

    # Changing the look and fields later is free and keeps the brief.
    used = (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["used"]
    r = await client.put(
        f"{API}/agents/{org.agent_id}/instant",
        json={"page": dict(page, style="elegant", form_fields=["city"])},
        headers=org.h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["page"]["style"] == "elegant" and r.json()["page"]["brief"]
    assert (await client.get(f"{API}/billing", headers=org.h)).json()["minutes"]["used"] == used
    assert 'name="city"' in (await client.get(f"/p/{slug}")).text


def test_old_pages_still_render() -> None:
    from app.modules.instant.page import render_page  # noqa: PLC0415

    old = {k: v for k, v in PAGE.items() if k not in ("style", "form_fields", "steps")}
    out = render_page(old, business="X", consent_text="ok")
    assert "Share your number" in out and "--bg:#f6f7fb" in out  # default steps, fresh look


# ---------- logo and photos ----------


def _picture(w: int = 800, h: int = 600, fmt: str = "JPEG", exif: bool = False) -> bytes:
    import io  # noqa: PLC0415

    from PIL import Image  # noqa: PLC0415

    img = Image.new("RGB", (w, h), (200, 120, 40))
    out = io.BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x010F], ex[0x0110] = "PhoneMaker", "Model X"  # camera details
        img.save(out, fmt, exif=ex)
    else:
        img.save(out, fmt)
    return out.getvalue()


async def _upload(
    client: httpx.AsyncClient, org: Org, data: bytes, kind: str = "photo", name: str = "a.jpg"
) -> httpx.Response:
    return await client.post(
        f"{API}/agents/{org.agent_id}/instant/media",
        files={"file": (name, data, "image/jpeg")},
        data={"kind": kind},
        headers=org.h,
    )


async def test_logo_and_photos_on_the_page(client: httpx.AsyncClient, factory: Factory) -> None:
    org, setup = await live_org(client, factory, source_mode="page")
    await client.put(
        f"{API}/agents/{org.agent_id}/instant", json={"page": dict(PAGE)}, headers=org.h
    )
    slug = setup["page_url"].rsplit("/", 1)[1]

    r = await _upload(client, org, _picture(300, 300, "PNG"), kind="logo", name="logo.png")
    assert r.status_code == 200, r.text
    logo = r.json()["media"]["logo"]
    r = await _upload(client, org, _picture(4000, 3000, exif=True))
    assert r.status_code == 200, r.text
    first = r.json()["media"]["photos"][0]
    r = await _upload(client, org, _picture())
    second = r.json()["media"]["photos"][1]
    assert r.json()["page_path"] == f"/p/{slug}"

    # Served cleaned: WebP, shrunk to web size, no EXIF (GPS) left.
    import io  # noqa: PLC0415

    from PIL import Image  # noqa: PLC0415

    r = await client.get(f"/p/{slug}/img/{first}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(r.content)) as img:
        assert img.format == "WEBP" and max(img.size) == 1600
        assert not img.getexif()

    # The page uses them: logo in the bar, first photo as the big top picture.
    page_html = (await client.get(f"/p/{slug}")).text
    assert f"/p/{slug}/img/{logo}" in page_html and f"/p/{slug}/img/{first}" in page_html
    assert 'class="hero photo"' in page_html

    # Make the second photo the cover.
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/media/{second}/cover", headers=org.h
    )
    assert r.json()["media"]["photos"] == [second, first]

    # Removed: no longer served.
    r = await client.delete(f"{API}/agents/{org.agent_id}/instant/media/{first}", headers=org.h)
    assert r.status_code == 200 and r.json()["media"]["photos"] == [second]
    assert (await client.get(f"/p/{slug}/img/{first}")).status_code == 404
    # A new logo replaces the old one.
    r = await _upload(client, org, _picture(200, 200, "PNG"), kind="logo", name="l2.png")
    assert r.json()["media"]["logo"] != logo
    assert (await client.get(f"/p/{slug}/img/{logo}")).status_code == 404

    # Another org can't add, remove or see them.
    other = await ready_org(client, factory)
    r = await client.post(
        f"{API}/agents/{org.agent_id}/instant/media",
        files={"file": ("a.jpg", _picture(), "image/jpeg")},
        headers=other.h,
    )
    assert r.status_code == 404
    r = await client.delete(f"{API}/agents/{org.agent_id}/instant/media/{second}", headers=other.h)
    assert r.status_code == 404


async def test_bad_pictures_are_refused(client: httpx.AsyncClient, factory: Factory) -> None:
    org, setup = await live_org(client, factory, source_mode="page")
    slug = setup["page_url"].rsplit("/", 1)[1]
    r = await _upload(client, org, b"<svg onload=alert(1)></svg>", name="x.svg")
    assert r.status_code == 415
    r = await _upload(client, org, b"GIF89a" + b"\0" * 100, name="x.gif")
    assert r.status_code == 415
    r = await _upload(client, org, _picture(120, 90))
    assert r.status_code == 422  # too small for a photo
    r = await _upload(client, org, _picture(), kind="banner")
    assert r.status_code == 422
    r = await _upload(client, org, b"\xff\xd8" + b"\0" * (8 * 1024 * 1024 + 10))
    assert r.status_code == 413
    for _ in range(6):
        assert (await _upload(client, org, _picture(400, 300))).status_code == 200
    r = await _upload(client, org, _picture(400, 300))
    assert r.status_code == 422 and "up to 6" in r.text
    # Unknown or made-up ids are never served.
    assert (await client.get(f"/p/{slug}/img/{'a' * 32}")).status_code == 404
    assert (await client.get(f"/p/{slug}/img/..%2F..%2Fsecret")).status_code == 404


@pytest.mark.parametrize("style", page_html.STYLES)
@pytest.mark.parametrize("accent", sorted(page_html.ACCENTS))
def test_every_colour_and_look_can_be_read(accent: str, style: str) -> None:
    """The colours of the lead page as CSS mixes them. 4.5 for text, 3 for large text."""
    a, t = page_html.ACCENTS[accent], page_html.THEMES[style]
    mix, contrast = page_html.mix, page_html.contrast
    words, dark = page_html.word_colour(style, a), mix(a, 0.85, "#000000")
    share, base = page_html.HERO_TINT[style]
    hero = [mix(a, share, base), t["bg"]]
    alt = mix(t["card"], 0.55, t["bg"])
    plain = [t["bg"], t["card"], alt]
    band_end = {
        "fresh": mix(a, 0.55, "#14131a"),
        "bold": "#0c0b10",
        "elegant": mix(a, 0.7, "#1f1b16"),
        "warm": mix(a, 0.7, "#7a2e00"),
        "minimal": "#111111",
    }[style]
    for words_in, behind, least in [
        (words, [*plain, mix(a, 0.12, t["bg"]), mix(a, 0.12, t["card"])], 4.5),
        (t["ink"], [*plain, mix(a, 0.1, t["card"])], 4.5),
        (t["muted"], plain, 4.5),
        (t["hero_ink"], hero, 4.5),
        (t["hero_muted"], [*hero, *plain], 4.5),
        (words, hero, 3),
        (mix(words, 0.6, t["hero_ink"]), hero, 3),
        ("#ffffff", [a, dark, "#15803d"], 4.5),
    ]:
        for colour in behind:
            assert contrast(words_in, colour) >= least, (words_in, colour)
    for colour in (dark, mix(a, 0.55, "#0b0614"), band_end):  # 90% white on the filled boxes
        assert contrast(mix("#ffffff", 0.9, colour), colour) >= 4.5, colour


def test_no_words_in_the_bare_accent_and_no_circles_behind_text() -> None:
    assert not re.search(r"(?<![-\w])color:var\(--a\)", page_html.STYLE)
    assert "orb" not in page_html.STYLE and ".side:before" not in page_html.STYLE


def test_the_hint_under_best_time_fits_every_choice_and_is_small() -> None:
    from app.modules.instant.page import _extra_fields, render_message  # noqa: PLC0415

    html = _extra_fields(
        {"form_fields": ["best_time"]}, {}, page_html.best_times((time(9), time(21)))
    )
    assert (
        "As soon as possible: we call you soon" in html and "Another choice: at that time" in html
    )
    css = render_message("x", "y")
    size = re.search(r"\.hint\{font-size:([\d.]+)px", css)
    consent = re.search(r"\.consent\{[^}]*font-size:([\d.]+)px", css)
    assert size and consent and float(size[1]) <= float(consent[1])


def test_a_short_number_gets_the_clear_phone_message() -> None:
    from app.common.phones import InvalidPhone, normalize_in  # noqa: PLC0415
    from app.modules.instant.schemas import TestLeadIn  # noqa: PLC0415

    typed = TestLeadIn(phone="98765", consent=True).phone  # not stopped by a technical message
    with pytest.raises(InvalidPhone, match="This number has 5 digits"):
        normalize_in(typed)
