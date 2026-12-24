"""Campaigns and the dispatcher (Phase 4 required tests):
- a duplicate start creates no duplicate jobs (sequential, parallel, idempotency key);
- concurrency and CPS limits hold under parallel dispatchers;
- paused and stopped campaigns dispatch nothing;
plus the gate at dial time, retries, completion and the FakeProvider lifecycle."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.calls.models import Call, CallEvent
from app.modules.campaigns.dispatcher import (
    VOICE_DOWN_KEY,
    dispatch_once,
    handle_provider_event,
    pause_for_voice_outage,
)
from app.modules.campaigns.models import CallSlot, Campaign, CampaignContact, DispatchRegistry
from app.modules.campaigns.waiting import why_waiting
from app.modules.compliance.dnd import StaticDnd
from app.modules.members.roles import Role
from app.modules.telephony.fake import FakeProvider, script_for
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

pytestmark = pytest.mark.usefixtures("clean")


async def count(engine: AsyncEngine, sql: str, **params: Any) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text(sql), params)).scalar_one())


async def statuses(engine: AsyncEngine, campaign_id: str) -> dict[str, int]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT status, count(*) FROM calls WHERE campaign_id = :c GROUP BY status"),
            {"c": campaign_id},
        )
        return {s: int(n) for s, n in rows}


async def org_with_contacts(
    client: httpx.AsyncClient, factory: Factory, n: int, *, last: int = 0
) -> Org:
    org = await ready_org(client, factory)
    for i in range(n):
        await contact(client, org, mobile(i, last))
    return org


async def play(
    app_engine: AsyncEngine,
    settings: ApiSettings,
    org: Org,
    call_id: uuid.UUID,
    at: datetime | None = None,
) -> None:
    """Run FakeProvider's scripted events for one call, as the worker task would."""
    when = at or calling_hours()
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        call = await s.get(Call, call_id)
        assert call is not None and call.to_e164 is not None
        for event in script_for(call.to_e164):
            await handle_provider_event(
                s,
                call_id,
                event.status,
                settings,
                hangup_cause=event.hangup_cause,
                occurred_at=when,
            )
        await s.commit()


# ---------- launch ----------


async def test_start_creates_one_job_and_one_queued_call_per_contact(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await org_with_contacts(client, factory, 3)
    c = await started(client, org)
    assert c["status"] == "running"
    assert c["progress"]["total"] == 3 and c["progress"]["queued"] == 3
    assert await statuses(engine, c["id"]) == {"queued": 3}
    keys = await count(
        engine,
        "SELECT count(*) FROM calls WHERE campaign_id = :c AND idempotency_key LIKE :k",
        c=c["id"],
        k="call:%:1",
    )
    assert keys == 3
    assert await count(engine, "SELECT count(*) FROM dispatch_registry") == 1


async def test_duplicate_start_creates_no_duplicate_jobs(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await org_with_contacts(client, factory, 3)
    c = await started(client, org)
    again = await client.post(f"{API}/campaigns/{c['id']}/start", headers=org.h)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "campaign_already_launched"
    assert await count(engine, "SELECT count(*) FROM campaign_contacts") == 3
    assert await count(engine, "SELECT count(*) FROM calls") == 3


async def test_parallel_duplicate_starts_create_jobs_once(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await org_with_contacts(client, factory, 4)
    c = await campaign(client, org)
    results = await asyncio.gather(
        *[client.post(f"{API}/campaigns/{c['id']}/start", headers=org.h) for _ in range(5)]
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [202, 409, 409, 409, 409]
    assert await count(engine, "SELECT count(*) FROM campaign_contacts") == 4
    assert await count(engine, "SELECT count(*) FROM calls") == 4


async def test_idempotency_key_replays_the_first_response(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await org_with_contacts(client, factory, 2)
    c = await campaign(client, org)
    h = {**org.h, "Idempotency-Key": "launch-1"}
    first = await client.post(f"{API}/campaigns/{c['id']}/start", headers=h)
    second = await client.post(f"{API}/campaigns/{c['id']}/start", headers=h)
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert first.json()["jobs_created"] == 2
    assert await count(engine, "SELECT count(*) FROM calls") == 2


async def test_start_refuses_when_compliance_is_not_ready(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org = await ready_org(
        client,
        factory,
        profile={"kyc_status": "submitted", "a2p_declaration_status": "not_declared"},
    )
    await contact(client, org, mobile(1))
    c = await campaign(client, org)
    r = await client.post(f"{API}/campaigns/{c['id']}/start", headers=org.h)
    assert r.status_code == 422
    codes = {x["code"] for x in r.json()["error"]["details"]["reasons"]}
    assert {"kyc_not_approved", "a2p_not_declared"} <= codes
    assert await count(engine, "SELECT count(*) FROM campaign_contacts") == 0
    assert (await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)).json()[
        "status"
    ] == "draft"


async def test_start_refuses_wrong_series_and_empty_audience(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    promo = await campaign(client, org, call_category="promotional", content_category="real_estate")
    r = await client.post(f"{API}/campaigns/{promo['id']}/start", headers=org.h)
    assert r.status_code == 422
    assert "series_not_allowed" in {x["code"] for x in r.json()["error"]["details"]["reasons"]}
    empty = await campaign(client, org, audience={"tags": ["nobody"]})
    r = await client.post(f"{API}/campaigns/{empty['id']}/start", headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "audience_empty"


async def test_audience_by_tag(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1), tags=["hot"])
    await contact(client, org, mobile(2), tags=["cold"])
    await contact(client, org, mobile(3), tags=["Hot", "vip"])
    c = await started(client, org, audience={"tags": ["hot"]})
    assert c["progress"]["total"] == 2


async def test_viewer_cannot_start(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await org_with_contacts(client, factory, 1)
    c = await campaign(client, org)
    viewer = await as_role(factory, org, Role.VIEWER)
    r = await client.post(f"{API}/campaigns/{c['id']}/start", headers=viewer)
    assert r.status_code == 403


async def test_other_org_cannot_see_or_start(client: httpx.AsyncClient, factory: Factory) -> None:
    org = await org_with_contacts(client, factory, 1)
    c = await campaign(client, org)
    other = await ready_org(client, factory)
    assert (await client.get(f"{API}/campaigns/{c['id']}", headers=other.h)).status_code == 404
    r = await client.post(f"{API}/campaigns/{c['id']}/start", headers=other.h)
    assert r.status_code == 404


# ---------- dispatching ----------


async def test_nobody_is_rung_while_the_voice_vendor_has_no_credits(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1)
    c = await started(client, org)
    d = deps(app_engine, settings)
    await pause_for_voice_outage(d.redis)
    assert (await dispatch_once(d)).dialled == 0
    assert await statuses(engine, c["id"]) == {"queued": 1}  # waits, is not lost
    await d.redis.delete(VOICE_DOWN_KEY)  # the pause expires by itself after 5 minutes
    assert (await dispatch_once(d)).dialled == 1


async def test_dispatch_dials_through_fake_provider_and_completes(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 2)
    c = await started(client, org)
    provider = FakeProvider()
    stats = await dispatch_once(deps(app_engine, settings, provider=provider))
    assert stats.dialled == 2 and len(provider.dialled) == 2
    assert await statuses(engine, c["id"]) == {"initiating": 2}
    assert await count(engine, "SELECT count(*) FROM call_slots") == 2
    for req in provider.dialled:
        await play(app_engine, settings, org, req.call_id)
    assert await statuses(engine, c["id"]) == {"completed": 2}
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0
    got = (await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)).json()
    assert got["status"] == "completed"
    assert got["progress"]["done"] == 2 and got["progress"]["outcomes"] == {"completed": 2}
    assert await count(engine, "SELECT count(*) FROM dispatch_registry") == 0
    # Every status change is in the append-only history.
    events = await count(engine, "SELECT count(*) FROM call_events WHERE NOT ignored")
    assert events == 2 * 6  # validating, initiating, ringing, answered, in_progress, completed


async def test_results_say_what_came_of_every_person(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 7)
    await contact(client, org, mobile(8, 6))  # does not answer
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE organizations SET max_concurrent_calls = 50 WHERE id = :o"), {"o": org.id}
        )
    wide = replace_settings(settings, provider_cps=100, provider_max_concurrent=50)
    c = await started(client, org, max_concurrent=50)
    url = f"{API}/campaigns/{c['id']}/results"
    r = (await client.get(url, headers=org.h)).json()
    assert r["reached"] == 0 and r["counts"]["waiting"] == r["total"] == 8

    provider = FakeProvider()
    await dispatch_once(deps(app_engine, wide, provider=provider))
    for req in provider.dialled:
        await play(app_engine, wide, org, req.call_id)
    async with engine.begin() as conn:
        talked = [
            row.id
            for row in await conn.execute(
                text("SELECT id FROM calls WHERE status = 'completed' ORDER BY to_e164")
            )
        ]
        assert len(talked) == 7
        outcomes = ["interested", "meeting_scheduled", "callback_requested", "not_interested"]
        for call_id, outcome in zip(
            talked, [*outcomes, "not_interested", "no_speech", "interested"], strict=True
        ):
            await conn.execute(
                text(
                    "INSERT INTO call_analytics (id, organization_id, call_id, status, source, "
                    "outcome, summary, input_tokens, output_tokens, attempts) VALUES "
                    "(gen_random_uuid(), :o, :c, 'done', 'llm', :r, 'Short.', 0, 0, 1)"
                ),
                {"o": org.id, "c": call_id, "r": outcome},
            )
        await conn.execute(
            text("UPDATE calls SET end_reason = 'opt_out' WHERE id = :c"), {"c": talked[4]}
        )
        await conn.execute(
            text(
                "INSERT INTO appointments (id, organization_id, kind, status, source, starts_at, "
                "ends_at, name, details, notes, call_id) VALUES (gen_random_uuid(), :o, "
                "'appointment', 'booked', "
                "'voice_agent', now(), now() + interval '30 min', 'A', '', '', :c)"
            ),
            {"o": org.id, "c": talked[6]},
        )
    r = (await client.get(url, headers=org.h)).json()
    assert {k: v for k, v in r["counts"].items() if v} == {
        "opted_out": 1,
        "booked": 2,  # one by the analysis, one in the calendar
        "interested": 1,
        "callback": 1,
        "not_interested": 1,
        "silent": 1,
        r["items"][-1]["result"]: 1,  # no answer: waits for its next try, or not reached
    }
    # The campaign itself carries the same counts, from the same moment as its progress.
    got = (await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)).json()
    assert got["results"] == {"reached": 6, "counts": r["counts"]}
    progress = got["progress"]
    assert progress["total"] == 8 == sum(r["counts"].values())
    assert progress["queued"] + progress["active"] == r["counts"]["waiting"]
    # A failed call says why, as the calls list does.
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE calls SET status = 'failed', answered_at = NULL, hangup_cause = "
                "'Invalid Destination' WHERE id = :c"
            ),
            {"c": talked[5]},
        )
    failed = (await client.get(url, params={"result": "not_reached"}, headers=org.h)).json()
    assert {(p["status"], p["hangup_cause"]) for p in failed["items"]} >= {
        ("failed", "Invalid Destination")
    }
    assert r["reached"] == 6 and r["items"][-1]["result"] in {"waiting", "not_reached"}
    one = (await client.get(url, params={"result": "opted_out"}, headers=org.h)).json()
    assert one["total"] == 1 and one["items"][0]["call_id"] == str(talked[4])
    assert "*" in one["items"][0]["to_masked"] or "•" in one["items"][0]["to_masked"]
    other = await ready_org(client, factory)
    assert (await client.get(url, headers=other.h)).status_code == 404


async def test_paused_campaign_dispatches_nothing(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 3)
    c = await started(client, org)
    r = await client.post(f"{API}/campaigns/{c['id']}/pause", headers=org.h)
    assert r.json()["status"] == "paused"
    provider = FakeProvider()
    for _ in range(3):
        await dispatch_once(deps(app_engine, settings, provider=provider))
    assert provider.dialled == []
    assert await statuses(engine, c["id"]) == {"queued": 3}
    await client.post(f"{API}/campaigns/{c['id']}/resume", headers=org.h)
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert len(provider.dialled) == 2  # the org's plan limit (ORG_DEFAULT_MAX_CONCURRENT=2)


async def test_stopped_campaign_dispatches_nothing_and_cancels_queued(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 3)
    c = await started(client, org)
    r = await client.post(f"{API}/campaigns/{c['id']}/stop", json={}, headers=org.h)
    assert r.json()["status"] == "stopped"
    assert await statuses(engine, c["id"]) == {"cancelled": 3}
    provider = FakeProvider()
    for _ in range(2):
        await dispatch_once(deps(app_engine, settings, provider=provider))
    assert provider.dialled == []
    assert await count(engine, "SELECT count(*) FROM dispatch_registry") == 0
    assert (
        await client.post(f"{API}/campaigns/{c['id']}/resume", headers=org.h)
    ).status_code == 409


async def test_stop_with_live_calls_waits_for_them(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 3)
    c = await started(client, org, max_concurrent=1)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert len(provider.dialled) == 1
    r = await client.post(f"{API}/campaigns/{c['id']}/stop", json={}, headers=org.h)
    assert r.json()["status"] == "stopping"
    assert await statuses(engine, c["id"]) == {"initiating": 1, "cancelled": 2}
    await play(app_engine, settings, org, provider.dialled[0].call_id)
    got = (await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)).json()
    assert got["status"] == "stopped"


@pytest.mark.parametrize("dispatchers", [4])
async def test_concurrency_limits_hold_under_parallel_dispatchers(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    dispatchers: int,
) -> None:
    """Campaign limit 3, two campaigns in one org, org limit 4: never more in flight."""
    org = await org_with_contacts(client, factory, 12)
    a = await started(client, org, max_concurrent=3)
    b = await started(client, org, max_concurrent=3, name="Second")
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE organizations SET max_concurrent_calls = 4 WHERE id = :o"), {"o": org.id}
        )
    wide = replace_settings(settings, provider_cps=100, provider_max_concurrent=50)
    provider = FakeProvider()
    for _ in range(3):  # several rounds of parallel passes
        await asyncio.gather(
            *[dispatch_once(deps(app_engine, wide, provider=provider)) for _ in range(dispatchers)]
        )
    in_flight = await count(
        engine,
        "SELECT count(*) FROM calls WHERE status IN ('validating','initiating','ringing',"
        "'answered','in_progress')",
    )
    assert in_flight == 4 == len(provider.dialled)
    assert await count(engine, "SELECT count(*) FROM call_slots") == 4
    per_campaign = [
        await count(engine, "SELECT count(*) FROM call_slots WHERE campaign_id = :c", c=x["id"])
        for x in (a, b)
    ]
    assert all(n <= 3 for n in per_campaign)
    # Each call was dialled once, never twice.
    assert len({r.call_id for r in provider.dialled}) == len(provider.dialled)


async def test_provider_concurrency_limit_spans_organizations(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    orgs = []
    for k in range(3):
        org = await ready_org(client, factory)
        for i in range(3):
            await contact(client, org, mobile(k * 10 + i))
        await started(client, org)
        orgs.append(org)
    limited = replace_settings(settings, provider_cps=100, provider_max_concurrent=5)
    provider = FakeProvider()
    await asyncio.gather(
        *[dispatch_once(deps(app_engine, limited, provider=provider)) for _ in range(4)]
    )
    assert len(provider.dialled) == 5
    assert await count(engine, "SELECT count(*) FROM call_slots") == 5


async def test_cps_limit_holds_under_parallel_dispatchers(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 8)
    await started(client, org, max_concurrent=50)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE organizations SET max_concurrent_calls = 50 WHERE id = :o"), {"o": org.id}
        )
    two_cps = replace_settings(settings, provider_cps=2, provider_max_concurrent=50)
    provider = FakeProvider()
    at = calling_hours()
    await asyncio.gather(
        *[dispatch_once(deps(app_engine, two_cps, provider=provider, now=at)) for _ in range(4)]
    )
    assert len(provider.dialled) == 2  # one wall-clock second: two attempts at most
    later = at + timedelta(seconds=1)
    await dispatch_once(deps(app_engine, two_cps, provider=provider, now=later))
    assert len(provider.dialled) == 4
    # The rest went back to the queue, not lost.
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 4


async def test_cps_meter_down_means_nothing_is_dialled(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    from redis.asyncio import Redis  # noqa: PLC0415

    org = await org_with_contacts(client, factory, 2)
    await started(client, org)
    dead = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider, redis=dead))
    assert provider.dialled == []
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 2


# ---------- the gate at dial time ----------


async def test_gate_runs_again_at_dial_time(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    keep = await contact(client, org, mobile(1))
    gone = await contact(client, org, mobile(2))
    c = await started(client, org)
    # After launch: one contact opts out.
    r = await client.post(f"{API}/contacts/{gone['id']}/opt-out", json={}, headers=org.h)
    assert r.json()["calls_cancelled"] == 1
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert [d.to_e164 for d in provider.dialled] == [keep["phone_e164"]]
    assert await statuses(engine, c["id"]) == {"initiating": 1, "cancelled": 1}


async def test_consent_revoked_after_start_blocks_with_reasons(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    person = await contact(client, org, mobile(1))
    c = await started(client, org)
    consent_id = (await client.get(f"{API}/contacts/{person['id']}", headers=org.h)).json()[
        "consents"
    ][0]["id"]
    await client.post(
        f"{API}/contacts/{person['id']}/consents/{consent_id}/revoke", json={}, headers=org.h
    )
    provider = FakeProvider()
    stats = await dispatch_once(deps(app_engine, settings, provider=provider))
    assert stats.blocked == 1 and provider.dialled == []
    async with engine.connect() as conn:
        reasons = (
            await conn.execute(
                text("SELECT blocked_reasons FROM calls WHERE campaign_id = :c"), {"c": c["id"]}
            )
        ).scalar_one()
    assert reasons == ["consent_missing"]
    await dispatch_once(deps(app_engine, settings, provider=provider))  # next pass finishes it
    got = (await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)).json()
    assert got["progress"]["blocked"] == 1 and got["status"] == "completed"


async def test_outside_the_window_calls_wait_for_it(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1)
    c = await started(client, org)
    night = calling_hours() + timedelta(hours=12)  # 22:30 IST
    provider = FakeProvider()
    stats = await dispatch_once(deps(app_engine, settings, provider=provider, now=night))
    assert stats.deferred == 1 and provider.dialled == []
    async with engine.connect() as conn:
        due = (
            await conn.execute(
                text("SELECT next_attempt_at FROM campaign_contacts WHERE campaign_id = :c"),
                {"c": c["id"]},
            )
        ).scalar_one()
    assert due == night + timedelta(hours=10, minutes=30)  # 09:00 IST next morning
    morning = due
    await dispatch_once(deps(app_engine, settings, provider=provider, now=morning))
    assert len(provider.dialled) == 1


async def test_the_campaign_page_says_why_people_wait(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await ready_org(client, factory)
    # Number ending 6 does not answer; 1 and 2 are ordinary people.
    for i, last in ((1, 6), (2, 1), (3, 2)):
        await contact(client, org, mobile(i, last))
    c = await started(client, org, max_attempts=2, retry_interval_min=30, max_concurrent=1)
    at = calling_hours()

    async def why(now: datetime) -> dict[str, tuple[int, datetime | None]]:
        async with create_sessionmaker(app_engine)() as s:
            await set_tenant(s, org_id=org.id)
            row = await s.get_one(Campaign, uuid.UUID(c["id"]))
            return {w.why: (w.people, w.at) for w in await why_waiting(s, settings, row, now)}

    # Nobody rung yet, a free line: they are simply next.
    assert await why(at) == {"next": (3, None)}
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider, now=at))
    assert len(provider.dialled) == 1
    assert await why(at) == {"lines": (2, None)}  # one line, in use
    # The one that rang waits for its second try (if it was the one who didn't answer).
    await play(app_engine, settings, org, provider.dialled[0].call_id, at)
    for i in (1, 2):
        then = at + timedelta(seconds=10 * i)  # not within one second: calls per second
        await dispatch_once(deps(app_engine, settings, provider=provider, now=then))
        await play(app_engine, settings, org, provider.dialled[-1].call_id, then)
    got = await why(at)
    assert list(got) == ["retry"] and got["retry"][0] == 1
    assert (got["retry"][1] or at) >= at + timedelta(minutes=30)

    # Another campaign with the same three people: just called, so a few minutes' wait.
    c = await started(client, org, name="Second")
    late = at + timedelta(minutes=1)
    got = await why(late)
    assert got["recent"][0] == 3 and at < (got["recent"][1] or at) <= at + timedelta(minutes=6)
    # At night they wait for the morning.
    night = at + timedelta(hours=12)
    await dispatch_once(deps(app_engine, settings, provider=provider, now=night))
    assert await why(night) == {"hours": (3, night + timedelta(hours=10, minutes=30))}

    r = await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)
    assert sum(w["people"] for w in r.json()["waiting"]) == 3
    await client.post(f"{API}/campaigns/{c['id']}/pause", json={}, headers=org.h)
    r = await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)
    assert r.json()["waiting"] == []  # paused: the status already says why


async def test_promotional_fails_closed_without_a_dnd_answer(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
    app: FastAPI,
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(
        f"{API}/phone-numbers",
        json={"number": "1401234567", "a2p_declared": True, "dlt_header_status": "approved"},
        headers=org.h,
    )
    promo_number = r.json()["id"]
    await contact(client, org, mobile(1), purpose="promotional")
    c = await started(
        client,
        org,
        call_category="promotional",
        content_category="real_estate",
        phone_number_id=promo_number,
    )
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider, dnd=StaticDnd("unknown")))
    assert provider.dialled == []
    async with engine.connect() as conn:
        reasons = (
            await conn.execute(
                text("SELECT blocked_reasons FROM calls WHERE campaign_id = :c"), {"c": c["id"]}
            )
        ).scalar_one()
    assert reasons == ["dnd_unverified"]


# ---------- retries and outcomes ----------


async def test_no_answer_is_retried_until_max_attempts(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1, last=6)  # FakeProvider: no answer
    c = await started(client, org, max_attempts=2, retry_interval_min=30)
    provider = FakeProvider()
    at = calling_hours()
    await dispatch_once(deps(app_engine, settings, provider=provider, now=at))
    await play(app_engine, settings, org, provider.dialled[0].call_id, at)
    assert await statuses(engine, c["id"]) == {"no_answer": 1, "queued": 1}
    # Not due yet.
    await dispatch_once(
        deps(app_engine, settings, provider=provider, now=at + timedelta(minutes=5))
    )
    assert len(provider.dialled) == 1
    retry_at = at + timedelta(minutes=30)

    async def shown() -> list[tuple[str, datetime]]:
        listed = (await client.get(f"{API}/calls", headers=org.h)).json()["items"]
        page = (await client.get(f"{API}/calls/{listed[0]['id']}", headers=org.h)).json()
        assert page["called_at"] == listed[0]["called_at"]
        return [(x["status"], datetime.fromisoformat(x["called_at"])) for x in listed]

    # The retry exists since the first call ended: it is listed with the time it is due, and
    # once dialled with that time; not with the first call's.
    waits, first = await shown()
    assert waits[0] == "queued" and waits[1] >= retry_at - timedelta(minutes=1)
    assert first[1] < waits[1] - timedelta(minutes=29)
    retry_at = max(retry_at, waits[1])
    await dispatch_once(deps(app_engine, settings, provider=provider, now=retry_at))
    assert abs((await shown())[0][1] - retry_at) < timedelta(seconds=5)
    assert len(provider.dialled) == 2
    async with engine.connect() as conn:
        keys = sorted(
            (
                await conn.execute(text("SELECT idempotency_key FROM calls ORDER BY attempt_no"))
            ).scalars()
        )
    assert [k.rsplit(":", 1)[1] for k in keys] == ["1", "2"]
    await play(app_engine, settings, org, provider.dialled[1].call_id, retry_at)
    assert await statuses(engine, c["id"]) == {"no_answer": 2}
    got = (await client.get(f"{API}/campaigns/{c['id']}", headers=org.h)).json()
    assert got["status"] == "completed" and got["progress"]["done"] == 1


async def test_busy_is_not_retried_unless_configured(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1, last=7)  # busy
    c = await started(client, org, retry_on=["no_answer"])
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    await play(app_engine, settings, org, provider.dialled[0].call_id)
    assert await statuses(engine, c["id"]) == {"busy": 1}


async def test_provider_rejection_fails_the_attempt(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1, last=9)  # rejected at dial
    c = await started(client, org, max_attempts=1)
    stats = await dispatch_once(deps(app_engine, settings))
    assert stats.failed == 1
    assert await statuses(engine, c["id"]) == {"failed": 1}
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0


async def test_late_and_duplicate_provider_events_are_ignored(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1)
    c = await started(client, org)
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    call_id = provider.dialled[0].call_id
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        # Hangup arrives before ring/answer: a provider fact, so it jumps to terminal.
        done = await handle_provider_event(s, call_id, "completed", settings)
        late = await handle_provider_event(s, call_id, "ringing", settings)
        dup = await handle_provider_event(s, call_id, "completed", settings)
        await s.commit()
    assert done.applied and not late.applied and not dup.applied
    assert await statuses(engine, c["id"]) == {"completed": 1}
    ignored = await count(engine, "SELECT count(*) FROM call_events WHERE ignored")
    assert ignored == 1  # the late ring; the duplicate is a no-op


async def test_one_number_is_never_dialled_twice_at_once(
    client: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    settings: ApiSettings,
) -> None:
    org = await org_with_contacts(client, factory, 1)
    await started(client, org)
    await started(client, org, name="Second")  # same contact queued in two campaigns
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 2
    provider = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=provider))
    assert len(provider.dialled) == 1
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 1


async def test_rls_hides_jobs_and_calls_from_other_orgs(
    client: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine
) -> None:
    org = await org_with_contacts(client, factory, 2)
    await started(client, org)
    other = await ready_org(client, factory)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=other.id)
        assert await s.scalar(select(func.count()).select_from(Call)) == 0
        assert await s.scalar(select(func.count()).select_from(CampaignContact)) == 0
        assert await s.scalar(select(func.count()).select_from(CallEvent)) == 0
        # The coordination tables are global but hold ids only.
        assert await s.scalar(select(func.count()).select_from(DispatchRegistry)) == 1
        assert await s.scalar(select(func.count()).select_from(CallSlot)) == 0


# ---------- CRUD ----------


async def test_campaign_crud_duplicate_and_live_edit_rules(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await org_with_contacts(client, factory, 1)
    c = await campaign(client, org)
    r = await client.patch(
        f"{API}/campaigns/{c['id']}", json={"max_attempts": 3, "weekdays": [4, 1]}, headers=org.h
    )
    assert r.status_code == 200 and r.json()["weekdays"] == [1, 4]
    r = await client.patch(
        f"{API}/campaigns/{c['id']}", json={"window_start": "22:00"}, headers=org.h
    )
    assert r.status_code == 422  # merged window would end before it starts
    assert r.json()["error"]["message"] == "The calling window must start before it ends"
    await client.post(f"{API}/campaigns/{c['id']}/start", headers=org.h)
    r = await client.patch(f"{API}/campaigns/{c['id']}", json={"max_attempts": 1}, headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["details"]["fields"] == ["max_attempts"]
    r = await client.patch(f"{API}/campaigns/{c['id']}", json={"priority": 5}, headers=org.h)
    assert r.status_code == 200 and r.json()["priority"] == 5
    assert (await client.delete(f"{API}/campaigns/{c['id']}", headers=org.h)).status_code == 409
    copy = await client.post(f"{API}/campaigns/{c['id']}/duplicate", headers=org.h)
    assert copy.status_code == 201
    assert copy.json()["status"] == "draft" and copy.json()["name"].endswith("(copy)")
    listed = (await client.get(f"{API}/campaigns", headers=org.h)).json()["items"]
    assert len(listed) == 2


async def test_campaign_needs_a_published_agent(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(f"{API}/agents", json={"name": "Draft only", "config": {}}, headers=org.h)
    body = {
        "name": "x",
        "agent_id": r.json()["id"],
        "call_category": "service",
        "audience": {"all": True},
    }
    r = await client.post(f"{API}/campaigns", json=body, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "agent_not_published"


async def test_preflight_explains_who_is_blocked(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    await contact(client, org, mobile(2), purpose=None)
    c = await campaign(client, org)
    r = await client.get(f"{API}/campaigns/{c['id']}/preflight", headers=org.h)
    facts = r.json()
    assert facts["will_call"] == 1 and facts["called_last_day"] == 0
    assert facts["credits_max"] == facts["will_call"] * 5  # the agent may talk 5 minutes
    assert facts["credits_usual"] is None and facts["credits_left"] > 0
    body = r.json()
    assert body["ready"] is True and body["audience_total"] == 2
    assert body["blocked"].get("consent_missing") == 1
    assert body["window"] == {"start": "09:00", "end": "21:00"}


def replace_settings(settings: ApiSettings, **changes: Any) -> ApiSettings:
    return settings.model_copy(update=changes)
