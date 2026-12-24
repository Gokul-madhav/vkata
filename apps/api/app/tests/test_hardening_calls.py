"""Phase 10, calls: late and repeated reports, the provider's own times, single-use stream
tokens, no needless polling, no double calls, no campaign or business starving another."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import Integer, bindparam, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.tasks import RecordingTaskQueue
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.billing.service import billed_seconds
from app.modules.calls.models import Call, Recording
from app.modules.calls.state import apply_transition
from app.modules.campaigns.dispatcher import dispatch_once, handle_provider_event
from app.modules.telephony.base import ProviderCallStatus
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.plivo.events import provider_time
from app.modules.telephony.processing import end_time, process_webhook
from app.modules.telephony.reconcile import reconcile_once
from app.modules.telephony.repair import RepairStats, stale_recordings_and_orphans
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, calling_hours, contact, deps, mobile, ready_org, started
from app.tests.test_instant import hook_path, live_org
from app.tests.test_telephony import (  # noqa: F401  (fixtures)
    HANGUP_DONE,
    PlivoLike,
    call_row,
    callback,
    count,
    dialled_call,
    drain,
    papp,
    pclient,
    psettings,
)
from app.tests.test_voice_internal import (  # noqa: F401  (fixtures)
    live_call,
    provider,
    svc,
    vapp,
    vclient,
    vsettings,
)

pytestmark = pytest.mark.usefixtures("clean")
SESSIONS = "/internal/v1/voice-sessions"


async def _move(app_engine: AsyncEngine, org: Org, call_id: uuid.UUID, *steps: str) -> None:
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        for to in steps:
            await apply_transition(s, call_id, to, source="provider", occurred_at=calling_hours())
        await s.commit()


# ---------- final report ----------


async def test_final_report_again_keeps_the_larger_totals(
    vclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    url = f"/internal/v1/calls/{call_id}/completed"

    async def report(reason: str, characters: int) -> int:
        body = {"end_reason": reason, "usage": {"tts_characters": characters}}
        r = await vclient.post(url, json=body, headers=h)
        assert r.status_code == 200, r.text
        return int(r.json()["stored"])

    assert await report("completed", 100) == 1
    assert await report("max_duration", 340) == 1  # a later, fuller report
    assert await report("completed", 100) == 0  # the first one, delivered again
    assert await count(engine, "SELECT quantity::int FROM usage_records") == 340
    assert await count(engine, "SELECT count(*) FROM usage_records") == 1
    assert (await call_row(app_engine, org, call_id)).end_reason == "completed"


async def test_late_transcript_lines_are_analysed(
    vclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    await _move(app_engine, org, call_id, "in_progress", "completed")
    async with engine.begin() as conn:  # analysed before the last lines arrived
        await conn.execute(text("DELETE FROM analysis_queue"))
        await conn.execute(
            text(
                "INSERT INTO call_analytics (id, organization_id, call_id, status, source, "
                "input_tokens, output_tokens, attempts) "
                "VALUES (gen_random_uuid(), :o, :c, 'done', 'llm', 0, 0, 1)"
            ),
            {"o": org.id, "c": call_id},
        )
    url = f"/internal/v1/calls/{call_id}/transcript-segments"
    segs = {"segments": [{"seq": 0, "speaker": "caller", "text": "Yes, book it."}]}
    h = svc(vsettings, org.id, call_id)
    assert (await vclient.post(url, json=segs, headers=h)).json()["stored"] == 1
    assert await count(engine, "SELECT count(*) FROM analysis_queue") == 1
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM analysis_queue"))
    assert (await vclient.post(url, json=segs, headers=h)).json()["stored"] == 0
    assert await count(engine, "SELECT count(*) FROM analysis_queue") == 0  # nothing new


# ---------- stream token ----------


async def test_stream_token_opens_one_stream(
    vclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, token = await live_call(vclient, factory, app_engine, vsettings)

    async def use(t: str, stream: str | None) -> tuple[int, str]:
        r = await vclient.post(SESSIONS, json={"token": t, "stream_id": stream})
        return r.status_code, r.json().get("error", {}).get("code", "")

    assert await use(token, "st-1") == (200, "")
    assert await use(token, "st-1") == (200, "")  # the same request, repeated
    assert await use(token, "st-2") == (409, "session_token_used")
    assert await use(token, None) == (409, "session_token_used")
    # Plivo asking the Answer URL again gives a new token: a real reconnect works.
    ids = {"CallUUID": f"plivo-{call_id.hex[:8]}", "RequestUUID": "req-1"}
    r = await callback(
        vclient, vsettings, "answer", org.id, call_id, {**ids, "CallStatus": "in-progress"}
    )
    fresh = r.text.split('extraHeaders="t=')[1].split('"')[0]
    if fresh != token:
        assert await use(fresh, "st-2") == (200, "")


# ---------- the provider's times ----------


def test_provider_times_are_utc() -> None:
    at = datetime(2026, 12, 22, 18, 25, 31, tzinfo=UTC)
    assert provider_time("2026-12-22 18:25:31") == at
    assert provider_time("2026-12-22 23:55:31+05:30") == at
    assert provider_time("") is None and provider_time("soon") is None


def test_end_time_is_the_providers_when_it_makes_sense() -> None:
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    call = Call(answered_at=now - timedelta(minutes=10))
    ended = now - timedelta(minutes=8)
    assert end_time(call, ended, now) == ended  # a callback processed 8 minutes late
    assert end_time(call, None, now) == now
    assert end_time(call, now + timedelta(seconds=30), now) == now  # clocks differ a little
    assert end_time(call, now - timedelta(minutes=10, seconds=1), now) == call.answered_at
    assert end_time(call, now + timedelta(hours=6), now) == now  # another time zone: not trusted
    assert end_time(call, now - timedelta(hours=6), now) == now


async def test_providers_talk_time_is_kept(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
    tasks: object,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered", "in_progress")
    r = await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    assert r.status_code == 200
    await drain(tasks, app_engine, psettings, org)  # type: ignore[arg-type]
    call = await call_row(app_engine, org, call_id)
    assert (call.status, call.duration_s, call.billed_duration_s) == ("completed", 42, 60)


# ---------- reconciler ----------


class CountingProvider(FakeProvider):
    asked = 0

    async def get_call(self, provider_call_id: str) -> ProviderCallStatus:
        self.asked += 1
        return await super().get_call(provider_call_id)


async def test_healthy_conversations_are_not_polled(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered", "in_progress")
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE calls SET provider_call_id = 'p-1'"))
    ended = ProviderCallStatus(
        state="ended", target_status="completed", duration_s=200, answered=True
    )
    provider = CountingProvider(statuses={"p-1": ended})  # noqa: F811
    sm, t0 = create_sessionmaker(app_engine), calling_hours()
    await reconcile_once(sm, psettings, provider, now=t0 + timedelta(minutes=3))
    assert provider.asked == 0
    # Longer than the agent may talk (300 s): its hangup callback was lost.
    later = t0 + timedelta(seconds=300 + psettings.call_time_limit_buffer_s + 5)
    assert (await reconcile_once(sm, psettings, provider, now=later)).settled == 1
    assert provider.asked == 1
    call = await call_row(app_engine, org, call_id)
    assert (call.status, call.duration_s) == ("completed", 200)  # not until we noticed


async def test_reported_end_is_looked_up_at_once(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered", "in_progress")
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE calls SET provider_call_id = 'p-1', end_reason = 'completed'")
        )
    provider = CountingProvider(  # noqa: F811
        statuses={"p-1": ProviderCallStatus(state="ended", target_status="completed")}
    )
    sm = create_sessionmaker(app_engine)
    at = calling_hours() + timedelta(minutes=3)
    assert (await reconcile_once(sm, psettings, provider, now=at)).settled == 1


async def test_a_lost_call_is_not_billed_as_talk_time(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
) -> None:
    """Answered, then no news for 15 minutes: the wait must not cost the business credits."""
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered")
    sm = create_sessionmaker(app_engine)
    late = calling_hours() + timedelta(seconds=psettings.reconcile_lost_after_s + 60)
    assert (await reconcile_once(sm, psettings, FakeProvider(), now=late)).lost == 1
    assert (await call_row(app_engine, org, call_id)).status == "failed"
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        assert await s.scalar(select(billed_seconds()).where(Call.id == call_id)) == 0
        # The provider's late hangup brings its own bill: kept for our records, still not charged.
        call = await s.get(Call, call_id)
        assert call is not None
        call.billed_duration_s = 60
        await s.flush()
        assert await s.scalar(select(billed_seconds()).where(Call.id == call_id)) == 0


async def test_days_until_we_noticed_the_end_are_not_talk_time(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
) -> None:
    """The app was off for 11 days; the provider only says that the call is over."""
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered", "in_progress")
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE calls SET provider_call_id = 'p-1'"))
    ended = ProviderCallStatus(state="ended", target_status="completed", answered=True)
    sm = create_sessionmaker(app_engine)
    late = calling_hours() + timedelta(days=11)
    done = await reconcile_once(sm, psettings, FakeProvider(statuses={"p-1": ended}), now=late)
    assert done.settled == 1
    call = await call_row(app_engine, org, call_id)
    assert (call.status, call.duration_s) == ("completed", None)

    async with sm() as s:  # saved by an old version: not counted in the business's credits
        await set_tenant(s, org_id=org.id)
        row = await s.get(Call, call_id)
        assert row is not None
        for seconds, counted in ((940_453, 0), (1_900, 1_900)):
            row.duration_s = seconds
            await s.flush()
            assert await s.scalar(select(billed_seconds()).where(Call.id == call_id)) == counted


async def test_a_hangup_handled_days_late_ends_when_the_news_came(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered", "in_progress")
    body = {"CallUUID": "plivo-uuid-1", "CallStatus": "completed", "AnswerTime": "x"}
    await callback(pclient, psettings, "hangup", org.id, call_id, body)
    t0 = calling_hours()
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE call_webhook_events SET received_at = :at WHERE event_type = 'hangup'"),
            {"at": t0 + timedelta(seconds=90)},
        )
        event_id = await conn.scalar(
            text("SELECT id FROM call_webhook_events WHERE event_type = 'hangup'")
        )
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        await process_webhook(s, psettings, event_id, now=t0 + timedelta(days=11))
        await s.commit()
    call = await call_row(app_engine, org, call_id)
    assert (call.status, call.duration_s) == ("completed", 90)


async def test_silence_because_our_voice_never_connected_is_free(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await _move(app_engine, org, call_id, "answered")
    await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    await drain(tasks, app_engine, psettings, org)

    async def charged() -> int | None:
        async with create_sessionmaker(app_engine)() as s:
            await set_tenant(s, org_id=org.id)
            return await s.scalar(select(billed_seconds()).where(Call.id == call_id))

    assert await charged() == 0
    # The voice had connected after all; that message was only late.
    late = {"Event": "StartStream", "StreamID": "st-9", "CallUUID": "plivo-uuid-1"}
    await callback(pclient, psettings, "stream", org.id, call_id, late)
    await drain(tasks, app_engine, psettings, org)
    assert await charged() == 60


async def test_a_call_without_voice_credits_is_free_and_rung_once_more(
    vclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    done = {"end_reason": "vendor_credits", "usage": {}, "sources": {}}
    url = f"/internal/v1/calls/{call_id}/completed"
    h = svc(vsettings, org.id, call_id)
    assert (await vclient.post(url, json=done, headers=h)).status_code == 200
    sm = create_sessionmaker(app_engine)
    for _ in range(2):  # a repeated hangup changes nothing
        async with sm() as s:
            await set_tenant(s, org_id=org.id)
            await handle_provider_event(s, call_id, "completed", vsettings)
            await s.commit()
    assert (await vclient.post(url, json=done, headers=h)).status_code == 200
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        call = await s.get(Call, call_id)
        assert call is not None
        call.billed_duration_s = 60
        await s.flush()
        assert await s.scalar(select(billed_seconds()).where(Call.id == call_id)) == 0
        again = (
            await s.execute(select(Call).where(Call.campaign_id == call.campaign_id))
        ).scalars()
        assert sorted((c.status, c.attempt_no) for c in again) == [("completed", 1), ("queued", 1)]


async def test_recording_that_never_came_is_marked_failed(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,  # noqa: F811
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    sm = create_sessionmaker(app_engine)
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        row = Recording(
            organization_id=org.id,
            call_id=call_id,
            provider="plivo",
            provider_recording_id="r-1",
            status="recording",
        )
        s.add(row)
        await s.commit()
        now = datetime.now(UTC)
        longest = timedelta(seconds=psettings.recording_max_s)
        for at, status in (
            (now + longest, "recording"),
            (now + longest + timedelta(minutes=61), "failed"),
        ):
            await set_tenant(s, org_id=org.id)
            await stale_recordings_and_orphans(s, psettings, org.id, at, RepairStats())
            await s.commit()
            await set_tenant(s, org_id=org.id)
            await s.refresh(row)
            assert row.status == status


# ---------- dispatcher ----------


async def test_busy_number_does_not_stop_the_campaign(
    client: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine, settings: ApiSettings
) -> None:
    """One contact is already on a call (another campaign): the others are still called."""
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    await started(client, org)
    first = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=first))
    assert len(first.dialled) == 1
    await contact(client, org, mobile(2))
    await started(client, org, name="Second")  # has both contacts
    second = FakeProvider()
    await dispatch_once(deps(app_engine, settings, provider=second))
    assert [r.to_e164 for r in second.dialled] == [mobile(2)]


async def test_no_second_call_minutes_after_a_conversation(
    client: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine, settings: ApiSettings
) -> None:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1))
    await started(client, org)
    await started(client, org, name="Second")
    provider, t0 = FakeProvider(), calling_hours()  # noqa: F811
    await dispatch_once(deps(app_engine, settings, provider=provider, now=t0))
    await _move(app_engine, org, provider.dialled[0].call_id, "answered", "completed")
    await dispatch_once(
        deps(app_engine, settings, provider=provider, now=t0 + timedelta(minutes=1))
    )
    assert len(provider.dialled) == 1
    await dispatch_once(
        deps(app_engine, settings, provider=provider, now=t0 + timedelta(minutes=6))
    )
    assert len(provider.dialled) == 2


async def test_businesses_take_turns_when_lines_are_short(
    client: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine, settings: ApiSettings
) -> None:
    """One line for everyone: a long campaign must not keep the other business waiting."""
    one_line = settings.model_copy(update={"provider_max_concurrent": 1})
    orgs = [await ready_org(client, factory) for _ in range(2)]
    for org in orgs:
        for i in range(3):
            await contact(client, org, mobile(i))
        await started(client, org)
    provider, t0 = FakeProvider(), calling_hours()  # noqa: F811
    for minute in range(4):
        at = t0 + timedelta(minutes=minute)
        await dispatch_once(deps(app_engine, one_line, provider=provider, now=at))
        last = provider.dialled[-1]
        org = next(o for o in orgs if o.id == last.organization_id)
        await _move(app_engine, org, last.call_id, "answered", "completed")
        async with create_sessionmaker(app_engine)() as s:
            await s.execute(text("DELETE FROM call_slots"))
            await s.commit()
    assert len(provider.dialled) == 4
    turns = [r.organization_id for r in provider.dialled]
    assert turns[0] == turns[2] != turns[1] == turns[3]


# ---------- instant leads ----------


async def test_a_number_cannot_be_rung_all_day_through_a_lead_page(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    org, setup = await live_org(client, factory)
    lead = {"phone": mobile(1), "consent": True}
    for _ in range(5):
        assert (await client.post(hook_path(setup), json=lead)).status_code == 202
        async with engine.begin() as conn:  # the call took place
            await conn.execute(text("UPDATE campaign_contacts SET status = 'done'"))
            await conn.execute(text("UPDATE calls SET status = 'completed'"))
    assert await count(engine, "SELECT count(*) FROM instant_leads WHERE call_id IS NOT NULL") == 3
    leads = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()
    assert [x["status"] for x in leads].count("held") == 2
    other = {"phone": mobile(2), "consent": True}
    assert (await client.post(hook_path(setup), json=other)).json()["status"] == "scheduled"


async def test_lead_retries_count_towards_the_daily_limit(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine
) -> None:
    """Three rings to a number a day, whether they come from new leads or from retries."""
    org, setup = await live_org(client, factory)
    lead = {"phone": mobile(1), "consent": True}
    assert (await client.post(hook_path(setup), json=lead)).json()["status"] == "scheduled"
    async with engine.begin() as conn:  # rung twice more as retries of the same lead
        await conn.execute(text("UPDATE campaign_contacts SET status = 'done'"))
        await conn.execute(text("UPDATE calls SET status = 'no_answer'"))
        cols = (
            "organization_id, campaign_id, campaign_contact_id, contact_id, agent_version_id, "
            "phone_number_id, provider, from_e164, to_e164, status, queued_at"
        )
        for n in (2, 3):
            await conn.execute(
                text(
                    f"INSERT INTO calls (id, attempt_no, idempotency_key, {cols}) "  # noqa: S608
                    f"SELECT gen_random_uuid(), :n, idempotency_key || '#' || :n, {cols} "
                    "FROM calls WHERE attempt_no = 1"
                ).bindparams(bindparam("n", type_=Integer)),
                {"n": n},
            )
    assert (await client.post(hook_path(setup), json=lead)).status_code == 202
    leads = (await client.get(f"{API}/agents/{org.agent_id}/instant/leads", headers=org.h)).json()
    assert sorted(x["status"] for x in leads).count("held") == 1


async def test_unstorable_characters_do_not_break_a_lead(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    _, setup = await live_org(client, factory)
    r = await client.post(
        hook_path(setup),
        content=b'{"phone":"'
        + mobile(1).encode()
        + b'","consent":true,"name":"R\\u0000avi\\ud800"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 202, r.text
    assert (await client.post(f"{API}/leads/a%00b", json={})).status_code == 404
    assert (await client.get("/p/a%00b")).status_code == 404
