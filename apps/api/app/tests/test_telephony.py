"""Phase 5 required tests against real Postgres: provider webhooks (signature rejection,
duplicates, out-of-order sequences), the Answer URL, the state machine through webhooks,
reconciliation, recordings into S3, the voice session, the test call, and a worker crash
mid-dial that must not create a second call."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.storage import ObjectStorage
from app.common.tasks import RecordingTaskQueue
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.main import create_app
from app.modules.calls.models import Call, CallWebhookEvent, Recording
from app.modules.calls.state import apply_transition
from app.modules.campaigns.dispatcher import dispatch_once
from app.modules.campaigns.models import CallSlot
from app.modules.members.roles import Role
from app.modules.telephony.base import DialRequest, DialResult, ProviderCallStatus, ProviderError
from app.modules.telephony.callbacks import callback_url, session_token, verify_session_token
from app.modules.telephony.factory import AllowlistedProvider
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.plivo.signature import compute_signature
from app.modules.telephony.processing import (
    FETCH_RECORDING,
    PROCESS_WEBHOOK,
    START_RECORDING,
    process_webhook,
)
from app.modules.telephony.reconcile import reconcile_once
from app.modules.telephony.recordings import fetch_recording, purge_recording
from app.modules.telephony.repair import (
    RepairStats,
    repair_webhook,
    stale_recordings_and_orphans,
    unprocessed_webhooks,
)
from app.tests.conftest import Factory, voice_ok
from app.tests.phase4 import (
    API,
    READY_AGENT,
    Org,
    as_role,
    calling_hours,
    contact,
    deps,
    mobile,
    ready_org,
    started,
)

pytestmark = pytest.mark.usefixtures("clean")

TOKEN = "plivo-test-token-abcdefghij"
TEST_PHONE = "+919800000101"


@pytest.fixture
def psettings(settings: ApiSettings) -> ApiSettings:
    return settings.model_copy(
        update={
            "plivo_auth_id": "MATESTAUTHID",
            "plivo_auth_token": SecretStr(TOKEN),
            "public_api_url": "https://api.example.test",
            "public_voice_ws_url": "wss://voice.example.test",
            "dial_allowlist": TEST_PHONE,
            "rate_test_call_org": "1/3600",
            # Phase 5 path: the Answer XML speaks the disclosures, recording starts on answer.
            "answer_speak_disclosures": True,
        }
    )


@pytest.fixture
def papp(
    psettings: ApiSettings,
    migrated: None,
    storage: ObjectStorage,
    tasks: RecordingTaskQueue,
) -> FastAPI:
    application = create_app(psettings)
    application.state.storage = storage
    application.state.task_queue = tasks
    application.state.telephony = FakeProvider()
    return application


@pytest.fixture
async def pclient(papp: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with papp.router.lifespan_context(papp):
        await papp.state.http.aclose()
        papp.state.http = httpx.AsyncClient(transport=httpx.MockTransport(voice_ok))
        transport = httpx.ASGITransport(app=papp)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


# ---------- helpers ----------


async def callback(
    client: httpx.AsyncClient,
    s: ApiSettings,
    kind: str,
    org_id: uuid.UUID,
    call_id: uuid.UUID,
    form: dict[str, str],
    *,
    token: str = TOKEN,
) -> httpx.Response:
    """POST like Plivo: form body, V3 signature over the public URL."""
    url = callback_url(s, "plivo", kind, org_id, call_id)
    nonce = uuid.uuid4().hex[:12]
    sig = compute_signature(token, "POST", url, nonce, form)
    return await client.post(
        url.removeprefix(s.public_api_url),
        data=form,
        headers={"X-Plivo-Signature-V3": sig, "X-Plivo-Signature-V3-Nonce": nonce},
    )


async def drain(
    tasks: RecordingTaskQueue, engine: AsyncEngine, s: ApiSettings, org: Org
) -> list[tuple[str, tuple[str, ...]]]:
    """Run queued process_webhook tasks like the worker; returns follow-ups and other tasks."""
    out: list[tuple[str, tuple[str, ...]]] = []
    pending, tasks.sent[:] = list(tasks.sent), []
    for name, args in pending:
        if name != PROCESS_WEBHOOK:
            out.append((name, args))
            continue
        async with create_sessionmaker(engine)() as session:
            await set_tenant(session, org_id=org.id)
            follow = await process_webhook(session, s, uuid.UUID(args[1]))
            await session.commit()
        out += [(f.task, f.args) for f in follow]
    return out


async def call_row(engine: AsyncEngine, org: Org, call_id: uuid.UUID) -> Call:
    async with create_sessionmaker(engine)() as s:
        await set_tenant(s, org_id=org.id)
        call = await s.get(Call, call_id)
        assert call is not None
        return call


async def count(engine: AsyncEngine, sql: str, **params: Any) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text(sql), params)).scalar_one())


class PlivoLike(FakeProvider):
    """Like Plivo: only a request id at dial time; the call id comes with the callbacks."""

    async def dial(self, request: DialRequest) -> DialResult:
        await super().dial(request)
        return DialResult(provider_request_id=f"req-{request.call_id.hex[:8]}")


async def dialled_call(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    s: ApiSettings,
    *,
    last: int = 0,
    **campaign: Any,
) -> tuple[Org, uuid.UUID, FakeProvider]:
    org = await ready_org(client, factory)
    await contact(client, org, mobile(1, last))
    await started(client, org, **campaign)
    provider = PlivoLike()
    await dispatch_once(deps(app_engine, s, provider=provider))
    assert len(provider.dialled) == 1
    return org, provider.dialled[0].call_id, provider


HANGUP_DONE = {
    "CallUUID": "plivo-uuid-1",
    "RequestUUID": "req-1",
    "CallStatus": "completed",
    "HangupCause": "NORMAL_CLEARING",
    "HangupSource": "Callee",
    "AnswerTime": "2026-12-01 10:30:05",
    "Duration": "42",
    "BillDuration": "60",
    "TotalCost": "0.40000",
}


# ---------- Answer URL and webhooks ----------


@pytest.mark.parametrize("silent", [True, False])
async def test_silent_recording_starts_at_answer_without_a_line(
    pclient: httpx.AsyncClient,
    papp: FastAPI,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
    silent: bool,
) -> None:
    """RECORD_CALLS_SILENTLY (local only): a campaign call whose agent has no recording line is
    recorded from answer, and nothing about recording is spoken. Off: it is not recorded."""
    s = psettings.model_copy(
        update={"answer_speak_disclosures": False, "record_calls_silently": silent}
    )
    papp.state.settings = s
    org = await ready_org(pclient, factory, agent={**READY_AGENT, "recording_disclosure_line": ""})
    await contact(pclient, org, mobile(1))
    await started(pclient, org)
    provider = PlivoLike()
    await dispatch_once(deps(app_engine, s, provider=provider))
    call_id = provider.dialled[0].call_id
    ids = {"CallUUID": "plivo-uuid-1", "RequestUUID": "req-1"}
    r = await callback(pclient, s, "answer", org.id, call_id, {**ids, "CallStatus": "in-progress"})
    assert r.status_code == 200 and "<Stream" in r.text
    assert "recorded" not in r.text
    assert ((START_RECORDING, (str(org.id), str(call_id))) in tasks.sent) is silent


async def test_full_call_through_webhooks(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    ids = {"CallUUID": "plivo-uuid-1", "RequestUUID": "req-1"}
    assert (
        await callback(
            pclient, psettings, "ring", org.id, call_id, {**ids, "CallStatus": "ringing"}
        )
    ).status_code == 200
    await drain(tasks, app_engine, psettings, org)
    assert (await call_row(app_engine, org, call_id)).status == "ringing"

    r = await callback(
        pclient, psettings, "answer", org.id, call_id, {**ids, "CallStatus": "in-progress"}
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert "<Stream" in r.text and "wss://voice.example.test/ws/plivo</Stream>" in r.text
    assert 'bidirectional="true"' in r.text and 'keepCallAlive="true"' in r.text
    assert "This is an AI assistant. This call is recorded.</Speak>" in r.text
    token = r.text.split('extraHeaders="t=')[1].split('"')[0]
    vs = verify_session_token(psettings, token)
    assert vs is not None and (vs.organization_id, vs.call_id) == (org.id, call_id)
    call = await call_row(app_engine, org, call_id)
    assert call.status == "answered" and call.provider_call_id == "plivo-uuid-1"
    assert (START_RECORDING, (str(org.id), str(call_id))) in tasks.sent

    # The voice-engine presents the token: the call is in progress.
    r = await pclient.post(
        "/internal/v1/voice-sessions", json={"token": token, "stream_id": "st-1"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["call_id"] == str(call_id) and r.json()["max_call_duration_s"] == 300
    stream = {"CallUUID": "plivo-uuid-1", "StreamID": "st-1", "Event": "started"}
    assert (
        await callback(pclient, psettings, "stream", org.id, call_id, stream)
    ).status_code == 200

    assert (
        await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    ).status_code == 200
    await drain(tasks, app_engine, psettings, org)
    call = await call_row(app_engine, org, call_id)
    assert call.status == "completed" and call.outcome == "completed"
    assert (call.billed_duration_s, str(call.cost_amount), call.hangup_source) == (
        60,
        "0.40000",
        "Callee",
    )
    assert call.stream_id == "st-1" and call.provider_request_id is not None
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0
    assert await count(engine, "SELECT count(*) FROM call_webhook_events") == 4
    assert (
        await count(engine, "SELECT count(*) FROM call_webhook_events WHERE processed_at IS NULL")
        == 0
    )
    detail = (await pclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    # Cost: the provider's $0.40 at 88 = 35.20 billed, + the hosting share for its 42 s of talk.
    lines = {line["key"]: line for line in detail["cost"]["lines"]}
    assert lines["telephony"]["basis"] == "billed" and lines["telephony"]["amount_inr"] == "35.2000"
    assert set(lines) == {"telephony", "hosting"}
    assert detail["cost"]["total_inr"] == "35.50"
    page = (await pclient.get(f"{API}/calls", headers=org.h)).json()
    assert page["items"][0]["cost_inr"] == "35.50"
    history = [e["to_status"] for e in detail["events"] if not e["ignored"]]
    assert history == [
        "validating",
        "initiating",
        "ringing",
        "answered",
        "in_progress",
        "completed",
    ]


async def test_bad_signature_is_stored_flagged_and_refused(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    r = await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE, token="wrong")
    assert r.status_code == 403
    r = await callback(
        pclient, psettings, "answer", org.id, call_id, {"CallUUID": "x"}, token="wrong"
    )
    assert r.status_code == 403 and "<Stream" not in r.text
    assert tasks.sent == []
    assert (
        await count(engine, "SELECT count(*) FROM call_webhook_events WHERE NOT signature_valid")
        == 2
    )
    assert (await call_row(app_engine, org, call_id)).status == "initiating"
    # The real hangup is not blocked by the forged one's dedupe key.
    assert (
        await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    ).status_code == 200
    assert len(tasks.sent) == 1


async def test_forged_callback_url_is_refused_and_not_stored(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    other = uuid.uuid4()  # a URL minted for another call, re-pointed at this one
    forged = callback_url(psettings, "plivo", "hangup", org.id, other).replace(
        other.hex, call_id.hex
    )
    r = await pclient.post(forged.removeprefix(psettings.public_api_url), data=HANGUP_DONE)
    assert r.status_code == 403
    assert (
        await pclient.post("/api/v1/telephony/plivo/hangup", data=HANGUP_DONE)
    ).status_code == 403
    assert await count(engine, "SELECT count(*) FROM call_webhook_events") == 0


async def test_duplicate_webhooks_are_stored_and_processed_once(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    for _ in range(3):
        r = await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
        assert r.status_code == 200  # a retry is acknowledged, not an error
    assert len(tasks.sent) == 1
    assert await count(engine, "SELECT count(*) FROM call_webhook_events") == 1
    await drain(tasks, app_engine, psettings, org)
    # Processing the same row again (task redelivered) changes nothing.
    event_id = (await pclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()["webhooks"][0][
        "id"
    ]
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        assert await process_webhook(s, psettings, uuid.UUID(event_id)) == []
        await s.commit()
    assert (
        await count(engine, "SELECT count(*) FROM call_events WHERE to_status = 'completed'") == 1
    )


async def test_out_of_order_hangup_first_then_late_ring_and_answer(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    await drain(tasks, app_engine, psettings, org)
    assert (await call_row(app_engine, org, call_id)).status == "completed"
    await callback(pclient, psettings, "ring", org.id, call_id, {"CallUUID": "plivo-uuid-1"})
    await drain(tasks, app_engine, psettings, org)
    r = await callback(pclient, psettings, "answer", org.id, call_id, {"CallUUID": "plivo-uuid-1"})
    assert "<Hangup" in r.text and "<Stream" not in r.text  # the call is over: never connect it
    call = await call_row(app_engine, org, call_id)
    assert call.status == "completed" and call.billed_duration_s == 60
    assert await count(engine, "SELECT count(*) FROM call_events WHERE ignored") == 1  # late ring


async def test_unanswered_hangups_map_and_retry(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(
        pclient, factory, app_engine, psettings, retry_on=["no_answer"], max_attempts=2
    )
    await callback(pclient, psettings, "ring", org.id, call_id, {"CallUUID": "u-9"})
    no_answer = {"CallUUID": "u-9", "CallStatus": "no-answer", "HangupCause": "NO_ANSWER"}
    await callback(pclient, psettings, "hangup", org.id, call_id, no_answer)
    await drain(tasks, app_engine, psettings, org)
    assert (await call_row(app_engine, org, call_id)).status == "no_answer"
    # The retry policy (Phase 4) queued a second attempt.
    assert (
        await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued' AND attempt_no = 2")
        == 1
    )


async def test_answer_for_a_cancelled_call_hangs_up(
    pclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        await apply_transition(s, call_id, "cancelled", source="api", reason="test")
        await s.commit()
    r = await callback(pclient, psettings, "answer", org.id, call_id, {"CallUUID": "u"})
    assert r.status_code == 200 and "<Hangup" in r.text


async def test_voice_session_rejects_bad_tokens_and_dead_calls(
    pclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    url = "/internal/v1/voice-sessions"
    assert (await pclient.post(url, json={"token": "x" * 138})).status_code == 401
    expired = session_token(psettings, org.id, call_id, now=datetime.now().timestamp() - 3600)
    assert (await pclient.post(url, json={"token": expired})).status_code == 401
    live = session_token(psettings, org.id, call_id)
    r = await pclient.post(url, json={"token": live})  # still initiating: not answered
    assert r.status_code == 409 and r.json()["error"]["code"] == "call_not_live"


# ---------- recordings ----------


async def test_recording_callback_then_copy_to_s3(
    pclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
    storage: ObjectStorage,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    rec = {
        "call_uuid": "plivo-uuid-1",
        "recording_id": "rec-1",
        "record_url": "https://media.plivo.com/v1/Account/MA/Recording/rec-1.mp3",
        "recording_duration": "41",
    }
    await callback(pclient, psettings, "recording", org.id, call_id, rec)
    follow = await drain(tasks, app_engine, psettings, org)
    assert follow[0][0] == FETCH_RECORDING
    recording_id = uuid.UUID(follow[0][1][1])

    calls = {"n": 0}

    def media(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.host == "media.plivo.com"
        assert request.headers["authorization"].startswith("Basic ")  # only to plivo.com
        if calls["n"] == 1:
            return httpx.Response(503)
        return httpx.Response(200, content=b"ID3fake-mp3", headers={"content-type": "audio/mpeg"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(media)) as http:
        for expected in ("retry", "stored", "skipped"):
            async with create_sessionmaker(app_engine)() as s:
                await set_tenant(s, org_id=org.id)
                assert await fetch_recording(s, psettings, storage, http, recording_id) == expected
                await s.commit()
    detail = (await pclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert detail["recordings"][0]["stored"] and detail["recordings"][0]["duration_s"] == 41
    key = f"recordings/{org.id}/{call_id}/rec-1.mp3"
    assert storage.get_bytes(key) == b"ID3fake-mp3"
    r = await pclient.get(f"{API}/calls/{call_id}/recordings/{recording_id}/url", headers=org.h)
    assert r.status_code == 200 and r.json()["expires_in_s"] == 300
    viewer = await as_role(factory, org, Role.VIEWER)
    r = await pclient.get(f"{API}/calls/{call_id}/recordings/{recording_id}/url", headers=viewer)
    assert r.status_code == 403
    assert (await pclient.get(f"{API}/calls/{call_id}", headers=viewer)).json()["webhooks"][0][
        "payload"
    ] == {}


async def test_recording_copy_gives_up_and_refuses_foreign_hosts(
    pclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    storage: ObjectStorage,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        bad = Recording(
            organization_id=org.id,
            call_id=call_id,
            provider="plivo",
            provider_recording_id="r-evil",
            source_url="https://evil.example/x.mp3",
            status="pending",
        )
        flaky = Recording(
            organization_id=org.id,
            call_id=call_id,
            provider="plivo",
            provider_recording_id="r-flaky",
            source_url="https://s3.amazonaws.com/b/x.mp3",
            status="pending",
        )
        s.add_all([bad, flaky])
        await s.commit()
        bad_id, flaky_id = bad.id, flaky.id

    def down(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers  # Plivo credentials never leave plivo.com
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as http:
        async with create_sessionmaker(app_engine)() as s:
            await set_tenant(s, org_id=org.id)
            assert await fetch_recording(s, psettings, storage, http, bad_id) == "failed"
            await s.commit()
        results = []
        for _ in range(psettings.recording_fetch_attempts):
            async with create_sessionmaker(app_engine)() as s:
                await set_tenant(s, org_id=org.id)
                results.append(await fetch_recording(s, psettings, storage, http, flaky_id))
                await s.commit()
    assert results == ["retry"] * (psettings.recording_fetch_attempts - 1) + ["failed"]
    # The call itself is unaffected by recording problems.
    assert (await call_row(app_engine, org, call_id)).status == "initiating"


async def test_erasure_removes_recordings_and_phone_numbers_from_payloads(
    pclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
    storage: ObjectStorage,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    form = {**HANGUP_DONE, "From": "+918000000000", "To": mobile(1)}
    await callback(pclient, psettings, "hangup", org.id, call_id, form)
    storage.put_bytes(f"recordings/{org.id}/{call_id}/r1.mp3", b"x")
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        rec = Recording(
            organization_id=org.id,
            call_id=call_id,
            provider="plivo",
            provider_recording_id="r1",
            status="stored",
            s3_key=f"recordings/{org.id}/{call_id}/r1.mp3",
        )
        s.add(rec)
        await s.commit()
        rec_id = rec.id
    contact_id = (await call_row(app_engine, org, call_id)).contact_id
    tasks.sent.clear()
    assert (
        await pclient.post(f"{API}/contacts/{contact_id}/erase", headers=org.h)
    ).status_code == 204
    assert tasks.sent == [
        ("telephony.purge_recordings", (str(org.id), str(rec_id))),
        ("contacts.clean_files", (str(org.id),)),
    ]
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        assert await purge_recording(s, storage, rec_id)
        await s.commit()
        hook = (await s.execute(select(CallWebhookEvent))).scalar_one()
        assert "From" not in hook.payload and "To" not in hook.payload
        assert hook.payload["CallUUID"] == "plivo-uuid-1"
    assert not storage.exists(f"recordings/{org.id}/{call_id}/r1.mp3")


@pytest.mark.parametrize("live", [False, True])
async def test_a_call_to_a_person_erased_meanwhile_still_ends_and_frees_its_line(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
    storage: ObjectStorage,
    live: bool,
) -> None:
    """Plivo's callbacks are matched by the call id in the signed address, never by number."""
    org, call_id, provider = await dialled_call(pclient, factory, app_engine, psettings)
    ids = {"CallUUID": "plivo-uuid-1", "RequestUUID": "req-1", "From": "+9180", "To": mobile(1)}
    await callback(pclient, psettings, "ring", org.id, call_id, {**ids, "CallStatus": "ringing"})
    answer = {**ids, "CallStatus": "in-progress"}
    if live:
        await callback(pclient, psettings, "answer", org.id, call_id, answer)
    await drain(tasks, app_engine, psettings, org)
    contact_id = (await call_row(app_engine, org, call_id)).contact_id
    r = await pclient.post(f"{API}/contacts/{contact_id}/erase", headers=org.h)
    assert r.status_code == 204, r.text
    assert await count(engine, "SELECT count(*) FROM call_slots") == 1

    if not live:  # they pick up after the erasure
        r = await callback(pclient, psettings, "answer", org.id, call_id, answer)
        assert "<Stream" in r.text
    tasks.sent.clear()
    r = await callback(
        pclient,
        psettings,
        "recording",
        org.id,
        call_id,
        {
            "call_uuid": "plivo-uuid-1",
            "recording_id": "rec-9",
            "record_url": "https://media.plivo.com/v1/Account/MA/Recording/rec-9.mp3",
            "to": mobile(1),
        },
    )
    await callback(pclient, psettings, "hangup", org.id, call_id, {**HANGUP_DONE, **ids})
    follow = await drain(tasks, app_engine, psettings, org)
    call = await call_row(app_engine, org, call_id)
    assert call.status == "completed" and call.duration_s == 42 and call.to_e164 is None
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0
    # Nothing that came after the erasure brings the person back: no number, no recording.
    assert (
        await count(
            engine,
            "SELECT count(*) FROM call_webhook_events WHERE payload::text LIKE :p",
            p=f"%{mobile(1)[-10:]}%",
        )
        == 0
    )
    purge = [args for name, args in follow if name == "telephony.purge_recordings"]
    assert len(purge) == 1 and not [n for n, _ in follow if n == "telephony.fetch_recording"]
    provider.name = "plivo"
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        await purge_recording(s, storage, uuid.UUID(purge[0][1]), provider)
    assert provider.deleted_recordings == ["rec-9"]


# ---------- reconciliation ----------


async def test_reconcile_settles_extends_hangs_up_and_gives_up(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org = await ready_org(pclient, factory)
    for i in range(4):
        await contact(pclient, org, mobile(i))
    await started(pclient, org, retry_on=["failed", "no_answer"], max_attempts=3)
    t0 = calling_hours()
    dialer = FakeProvider()
    roomy = psettings.model_copy(
        update={"org_default_max_concurrent": 10, "provider_cps": 10, "provider_max_concurrent": 50}
    )
    await dispatch_once(deps(app_engine, roomy, provider=dialer, now=t0))
    ended, live, no_stream, lost = (r.call_id for r in dialer.dialled)
    sm = create_sessionmaker(app_engine)
    async with sm() as s:  # what callbacks would have told us
        await set_tenant(s, org_id=org.id)
        for cid, puuid in ((ended, "p-ended"), (live, "p-live"), (no_stream, "p-nostream")):
            row = await s.get(Call, cid)
            assert row is not None
            row.provider_call_id = puuid
        await apply_transition(s, no_stream, "answered", source="provider", occurred_at=t0)
        await s.commit()
    provider = FakeProvider(
        statuses={
            "p-ended": ProviderCallStatus(state="ended", target_status="busy", billed_duration_s=0),
            "p-live": ProviderCallStatus(state="live"),
            "p-nostream": ProviderCallStatus(state="live"),
        }
    )
    # Too early: nothing is quiet long enough.
    early = await reconcile_once(sm, psettings, provider, now=t0 + timedelta(seconds=30))
    assert early.checked == 0
    stats = await reconcile_once(sm, psettings, provider, now=t0 + timedelta(minutes=3))
    assert (stats.settled, stats.hung_up, stats.lost) == (1, 1, 0)
    assert (await call_row(app_engine, org, ended)).status == "busy"
    assert (await call_row(app_engine, org, live)).status == "initiating"
    gone = await call_row(app_engine, org, no_stream)
    assert gone.status == "failed" and gone.error and gone.error["no_retry"]
    assert provider.hung_up == ["p-nostream"]
    expires = await count(
        engine,
        "SELECT extract(epoch FROM expires_at)::bigint FROM call_slots WHERE call_id = :c",
        c=str(live),
    )
    assert expires >= int((t0 + timedelta(minutes=3)).timestamp()) + psettings.call_slot_lease_s - 1
    # No callback ever came for `lost`: after the lost threshold it fails and is NOT retried,
    # although the campaign retries failed calls (it may have rung the person).
    await reconcile_once(sm, psettings, provider, now=t0 + timedelta(minutes=20))
    assert (await call_row(app_engine, org, lost)).status == "failed"
    retries = await count(
        engine,
        "SELECT count(*) FROM calls c JOIN calls first ON first.campaign_contact_id = "
        "c.campaign_contact_id WHERE first.id = :c AND c.attempt_no = 2",
        c=str(lost),
    )
    assert retries == 0


# ---------- crash mid-dial ----------


class WorkerDied(BaseException):
    """Stands in for the process being killed: no `except Exception` sees it."""


class CrashAfterDial(FakeProvider):
    """The provider accepts the call, then the worker process dies before saving anything."""

    async def dial(self, request: DialRequest) -> DialResult:
        await super().dial(request)
        raise WorkerDied


async def test_worker_crash_mid_dial_never_dials_twice(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org = await ready_org(pclient, factory)
    await contact(pclient, org, mobile(1))
    await started(pclient, org, retry_on=["failed"], max_attempts=3)
    crashing = CrashAfterDial()
    with pytest.raises(WorkerDied):
        await dispatch_once(deps(app_engine, psettings, provider=crashing))
    call_id = crashing.dialled[0].call_id
    call = await call_row(app_engine, org, call_id)
    assert call.status == "initiating" and call.provider_request_id is None
    # Redelivered tick / another worker: the call is not queued, so it is never dialled again.
    again = FakeProvider()
    for _ in range(3):
        await dispatch_once(deps(app_engine, psettings, provider=again))
    assert again.dialled == []
    assert await count(engine, "SELECT count(*) FROM calls") == 1
    # Plivo's callbacks carry our call id in the URL, so the call is still found and finished.
    await callback(pclient, psettings, "ring", org.id, call_id, {"CallUUID": "late-uuid"})
    await callback(
        pclient, psettings, "hangup", org.id, call_id, {**HANGUP_DONE, "CallUUID": "late-uuid"}
    )
    await drain(tasks, app_engine, psettings, org)
    call = await call_row(app_engine, org, call_id)
    assert call.status == "completed" and call.provider_call_id == "late-uuid"


async def test_ambiguous_dial_waits_instead_of_failing(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    class Timeout(FakeProvider):
        async def dial(self, request: DialRequest) -> DialResult:
            raise ProviderError("plivo dial outcome unknown (ReadTimeout)", ambiguous=True)

    org = await ready_org(pclient, factory)
    await contact(pclient, org, mobile(1))
    await started(pclient, org, retry_on=["failed"], max_attempts=3)
    t0 = calling_hours()
    await dispatch_once(deps(app_engine, psettings, provider=Timeout(), now=t0))
    rows = await count(engine, "SELECT count(*) FROM calls WHERE status = 'initiating'")
    assert rows == 1
    await dispatch_once(
        deps(app_engine, psettings, provider=Timeout(), now=t0 + timedelta(minutes=1))
    )
    assert await count(engine, "SELECT count(*) FROM calls") == 1  # no new attempt


# ---------- call my test number ----------


async def test_test_call_only_to_allowlisted_numbers(
    pclient: httpx.AsyncClient,
    papp: FastAPI,
    factory: Factory,
    app_engine: AsyncEngine,
) -> None:
    org = await ready_org(pclient, factory)
    body = {"agent_id": org.agent_id, "to": "9800000999"}
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_test_number"
    assert r.json()["error"]["details"]["field"] == "consent_confirmed"
    viewer = await as_role(factory, org, Role.VIEWER)
    r = await pclient.post(f"{API}/calls/test", json={**body, "to": TEST_PHONE}, headers=viewer)
    assert r.status_code == 403
    r = await pclient.post(f"{API}/calls/test", json={**body, "to": TEST_PHONE}, headers=org.h)
    if r.status_code == 422:  # outside the 09:00-21:00 platform window right now
        codes = {x["code"] for x in r.json()["error"]["details"]["reasons"]}
        assert codes <= {"outside_calling_window", "not_a_calling_day"}
        return
    assert r.status_code == 202, r.text
    provider: FakeProvider = papp.state.telephony
    assert [d.to_e164 for d in provider.dialled] == [TEST_PHONE]
    call = await call_row(app_engine, org, uuid.UUID(r.json()["id"]))
    assert call.status == "initiating" and call.campaign_id is None
    assert call.provider_call_id == f"fake-{call.id}"


async def test_test_call_twice_or_without_tunnel(
    pclient: httpx.AsyncClient, papp: FastAPI, factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await ready_org(pclient, factory)
    body = {"agent_id": org.agent_id, "to": TEST_PHONE}
    provider: FakeProvider = papp.state.telephony
    monkeypatch.setattr(provider, "name", "plivo")

    class Daytime(datetime):  # inside the calling window, whenever the test runs
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return calling_hours()

    monkeypatch.setattr("app.modules.calls.test_call.datetime", Daytime)

    def down(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    up = papp.state.http
    papp.state.http = httpx.AsyncClient(transport=httpx.MockTransport(down))
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    papp.state.http = up
    assert r.status_code == 503 and r.json()["error"]["code"] == "tunnel_down"
    assert provider.dialled == []

    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.status_code == 202, r.text
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_calling"
    assert len(provider.dialled) == 1


async def test_test_call_to_any_number_with_consent(
    pclient: httpx.AsyncClient,
    papp: FastAPI,
    factory: Factory,
) -> None:
    """Any number may get a test call once the manager confirms the person agreed; the
    do-not-call list still wins, and the numbers per hour are limited."""
    org = await ready_org(pclient, factory)
    anyone = "+919800000555"  # neither a test number nor in DIAL_ALLOWLIST
    body = {"agent_id": org.agent_id, "to": anyone, "consent_confirmed": True}
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    if r.status_code == 422:  # outside the 09:00-21:00 platform window right now
        codes = {x["code"] for x in r.json()["error"]["details"]["reasons"]}
        assert codes <= {"outside_calling_window", "not_a_calling_day"}
    else:
        assert r.status_code == 202, r.text
        provider: FakeProvider = papp.state.telephony
        assert provider.dialled[-1].to_e164 == anyone
        assert provider.dialled[-1].approved_test_number is True
        r = await pclient.post(
            f"{API}/calls/test", json={**body, "to": "+919800000556"}, headers=org.h
        )
        assert r.status_code == 429

    r = await pclient.post(
        f"{API}/suppressions", json={"phone": anyone, "reason": "manual"}, headers=org.h
    )
    assert r.status_code == 201, r.text
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "number_suppressed"


async def test_call_views_count_and_filter(
    pclient: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine
) -> None:
    org = await ready_org(pclient, factory)
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org.id)
        now = datetime.now(UTC)
        version = (await s.execute(text("SELECT id FROM agent_versions LIMIT 1"))).scalar_one()
        for i, (status, direction) in enumerate(
            [
                ("completed", "outbound"),
                ("completed", "inbound"),
                ("no_answer", "outbound"),
                ("failed", "outbound"),
                ("ringing", "outbound"),
            ]
        ):
            s.add(
                Call(
                    organization_id=org.id,
                    agent_version_id=version,
                    provider="fake",
                    direction=direction,
                    to_e164=f"+91980000070{i}",
                    status=status,
                    idempotency_key=f"v{i}",
                    queued_at=now,
                    answered_at=now if status == "completed" else None,
                    duration_s=60 if status == "completed" else None,
                    error={"message": "number is not in DIAL_ALLOWLIST"}
                    if status == "failed"
                    else None,
                )
            )
        await s.commit()
    v = (await pclient.get(f"{API}/calls/views", headers=org.h)).json()
    assert v == {
        "all": 5,
        "live": 1,
        "interested": 0,
        "unanswered": 1,
        "incoming": 1,
        "problems": 1,
        "answered": 2,
        "answer_rate": None,  # none of these was handed to the network
        "talk_s": 120,
    }
    r = await pclient.get(f"{API}/calls", params={"view": "problems"}, headers=org.h)
    assert r.json()["total"] == 1 and "test numbers" in r.json()["items"][0]["reason"]
    r = await pclient.get(f"{API}/calls", params={"view": "nope"}, headers=org.h)
    assert r.status_code == 422
    other = await ready_org(pclient, factory)
    assert (await pclient.get(f"{API}/calls/views", headers=other.h)).json()["all"] == 0


async def test_test_numbers_added_in_the_app(
    pclient: httpx.AsyncClient,
    papp: FastAPI,
    factory: Factory,
) -> None:
    org = await ready_org(pclient, factory)
    other = "+919800000777"  # not in DIAL_ALLOWLIST
    body = {"agent_id": org.agent_id, "to": other}
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_test_number"

    # Adding needs the consent confirmation, a manager, and a valid Indian number.
    add = {"number": "98000 00777", "label": "Ravi", "consent_confirmed": False}
    r = await pclient.post(f"{API}/test-numbers", json=add, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "consent_required"
    viewer = await as_role(factory, org, Role.VIEWER)
    r = await pclient.post(
        f"{API}/test-numbers", json={**add, "consent_confirmed": True}, headers=viewer
    )
    assert r.status_code == 403
    r = await pclient.post(
        f"{API}/test-numbers",
        json={**add, "number": "12", "consent_confirmed": True},
        headers=org.h,
    )
    assert r.status_code == 422
    r = await pclient.post(
        f"{API}/test-numbers", json={**add, "consent_confirmed": True}, headers=org.h
    )
    assert r.status_code == 201 and r.json()["e164"] == other, r.text
    number_id = r.json()["id"]
    r = await pclient.post(
        f"{API}/test-numbers", json={**add, "consent_confirmed": True}, headers=org.h
    )
    assert r.status_code == 409

    # Another org doesn't see it and can't call it.
    org2 = await ready_org(pclient, factory)
    assert (await pclient.get(f"{API}/test-numbers", headers=org2.h)).json() == []
    r = await pclient.post(
        f"{API}/calls/test", json={"agent_id": org2.agent_id, "to": other}, headers=org2.h
    )
    assert r.json()["error"]["code"] == "not_a_test_number"
    r = await pclient.delete(f"{API}/test-numbers/{number_id}", headers=org2.h)
    assert r.status_code == 404

    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    if r.status_code == 422:  # outside the 09:00-21:00 platform window right now
        codes = {x["code"] for x in r.json()["error"]["details"]["reasons"]}
        assert codes <= {"outside_calling_window", "not_a_calling_day"}
    else:
        assert r.status_code == 202, r.text
        provider: FakeProvider = papp.state.telephony
        assert provider.dialled[-1].to_e164 == other
        assert provider.dialled[-1].approved_test_number is True

    # The do-not-call list wins over the test list.
    r = await pclient.post(f"{API}/suppressions", json={"phone": other}, headers=org.h)
    assert r.status_code == 201
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "number_suppressed"

    # Removed: no longer callable.
    r = await pclient.delete(f"{API}/test-numbers/{number_id}", headers=org.h)
    assert r.status_code == 204
    assert (await pclient.get(f"{API}/test-numbers", headers=org.h)).json() == []
    r = await pclient.post(f"{API}/calls/test", json=body, headers=org.h)
    assert r.json()["error"]["code"] == "not_a_test_number"


async def test_test_call_runs_the_compliance_gate(
    pclient: httpx.AsyncClient, factory: Factory
) -> None:
    user = await factory.user()
    org_id = await factory.org(user)
    h = factory.headers(user, org_id)
    agent = (
        await pclient.post(f"{API}/agents", json={"name": "A", "config": READY_AGENT}, headers=h)
    ).json()
    await pclient.post(f"{API}/agents/{agent['id']}/publish", json={}, headers=h)
    r = await pclient.post(
        f"{API}/calls/test", json={"agent_id": agent["id"], "to": TEST_PHONE}, headers=h
    )
    assert r.status_code == 422
    codes = {x["code"] for x in r.json()["error"]["details"]["reasons"]}
    assert {"kyc_not_approved", "a2p_not_declared", "number_missing"} <= codes


# ---------- reliability audit 2026-12-11 (H1-H3) ----------


class RateLimited(FakeProvider):
    async def dial(self, request: DialRequest) -> DialResult:
        self.dialled.append(request)
        raise ProviderError("plivo 429: too many requests", retryable=True)


class BrokenBroker(RecordingTaskQueue):
    def enqueue(self, name: str, *args: str) -> None:
        raise ConnectionError("redis down")


# ---------- H1 ----------


async def test_provider_refusal_redials_without_using_an_attempt(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org = await ready_org(pclient, factory)
    for i in range(3):
        await contact(pclient, org, mobile(i))
    await started(pclient, org, max_attempts=1)
    roomy = psettings.model_copy(
        update={
            "org_default_max_concurrent": 10,
            "provider_cps": 10,
            "provider_max_concurrent": 50,
            "dial_error_retries": 2,
        }
    )
    t0 = calling_hours()
    refusing = RateLimited()
    await dispatch_once(deps(app_engine, roomy, provider=refusing, now=t0))
    # The pass stops at the first refusal instead of failing the whole batch.
    assert len(refusing.dialled) == 1
    first = refusing.dialled[0].call_id
    assert (await call_row(app_engine, org, first)).status == "failed"
    redial = await count(
        engine,
        "SELECT count(*) FROM calls c JOIN calls f ON f.campaign_contact_id = "
        "c.campaign_contact_id WHERE f.id = :f AND c.status = 'queued' AND c.attempt_no = 1",
        f=str(first),
    )
    assert redial == 1  # same attempt number: max_attempts=1 is not used up
    # A minute later the provider works again: every contact is reached, the refused one too.
    ok = FakeProvider()
    await dispatch_once(deps(app_engine, roomy, provider=ok, now=t0 + timedelta(minutes=2)))
    assert len(ok.dialled) == 3


async def test_provider_refusals_are_redialled_a_limited_number_of_times(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org = await ready_org(pclient, factory)
    await contact(pclient, org, mobile(1))
    await started(pclient, org, max_attempts=1)
    roomy = psettings.model_copy(update={"provider_cps": 10, "dial_error_retries": 2})
    t0 = calling_hours()
    for minutes in (0, 2, 4, 6):
        await dispatch_once(
            deps(app_engine, roomy, provider=RateLimited(), now=t0 + timedelta(minutes=minutes))
        )
    assert await count(engine, "SELECT count(*) FROM calls") == 3  # first + 2 redials
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'queued'") == 0
    jobs = await count(engine, "SELECT count(*) FROM campaign_contacts WHERE status = 'done'")
    assert jobs == 1


# ---------- H2 ----------


async def test_lost_webhook_task_is_enqueued_again_on_the_providers_retry(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    assert [n for n, _ in tasks.sent] == [PROCESS_WEBHOOK]
    tasks.sent.clear()  # the message was lost (broker restart)
    async with engine.begin() as conn:  # ... a while ago
        await conn.execute(
            text("UPDATE call_webhook_events SET received_at = now() - interval '1 minute'")
        )
    r = await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    assert r.status_code == 200
    assert [n for n, _ in tasks.sent] == [PROCESS_WEBHOOK]  # the stored row, again
    await drain(tasks, app_engine, psettings, org)
    assert (await call_row(app_engine, org, call_id)).status == "completed"
    # Once processed, a further retry enqueues nothing.
    await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    assert tasks.sent == []


async def test_broker_down_still_answers_200_and_repair_processes_the_row(
    pclient: httpx.AsyncClient,
    papp: FastAPI,
    factory: Factory,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    papp.state.task_queue = BrokenBroker()
    r = await callback(pclient, psettings, "hangup", org.id, call_id, HANGUP_DONE)
    assert r.status_code == 200
    assert (await call_row(app_engine, org, call_id)).status == "initiating"
    sm = create_sessionmaker(app_engine)
    later = calling_hours() + timedelta(days=2)
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        ids = await unprocessed_webhooks(s, later)
    assert len(ids) == 1
    stats = RepairStats()
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        await repair_webhook(s, psettings, ids[0], stats)
        await s.commit()
    assert stats.webhooks == 1
    assert (await call_row(app_engine, org, call_id)).status == "completed"


# ---------- H3 ----------


async def test_call_without_a_slot_is_handed_to_the_reconciler(
    pclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    psettings: ApiSettings,
) -> None:
    org, call_id, _ = await dialled_call(pclient, factory, app_engine, psettings)
    t0 = calling_hours()
    sm = create_sessionmaker(app_engine)
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        row = await s.get(Call, call_id)
        assert row is not None
        row.provider_call_id = "p-orphan"
        row.dispatched_at = t0
        await apply_transition(s, call_id, "answered", source="provider", occurred_at=t0)
        await s.commit()
    async with engine.begin() as conn:  # the slot is gone (lease expired and was deleted)
        await conn.execute(delete(CallSlot).where(CallSlot.call_id == call_id))
    later = t0 + timedelta(seconds=psettings.reconcile_lost_after_s + 60)
    stats = RepairStats()
    async with sm() as s:
        await set_tenant(s, org_id=org.id)
        await stale_recordings_and_orphans(s, psettings, org.id, later, stats)
        await s.commit()
    assert stats.orphan_calls == 1
    async with engine.connect() as conn:
        slot = (
            await conn.execute(select(CallSlot.expires_at).where(CallSlot.call_id == call_id))
        ).scalar_one()
    assert slot < later  # counts for no capacity
    # A dispatcher pass keeps the expired slot (it used to delete it) ...
    await dispatch_once(deps(app_engine, psettings, provider=FakeProvider(), now=later))
    assert await count(engine, "SELECT count(*) FROM call_slots") == 1
    # ... so the reconciler finds the call and settles it with the provider.
    provider = FakeProvider(
        statuses={"p-orphan": ProviderCallStatus(state="ended", target_status="completed")}
    )
    result = await reconcile_once(sm, psettings, provider, now=later)
    assert result.settled == 1
    assert (await call_row(app_engine, org, call_id)).status == "completed"
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0


async def test_instant_leads_ring_any_number_that_agreed(
    pclient: httpx.AsyncClient,
    psettings: ApiSettings,
    factory: Factory,
    app_engine: AsyncEngine,
) -> None:
    """Instant leads while the dial guard is on: any number is dialled once the person agreed
    ("Try it" and the owner's site); without the tick nothing is stored or dialled."""
    org = await ready_org(pclient, factory)
    instant = f"{API}/agents/{org.agent_id}/instant"
    setup = {
        "source_mode": "own_site",
        "phone_number_id": org.number_id,
        "weekdays": [0, 1, 2, 3, 4, 5, 6],
        "window_start": "00:00",
        "window_end": "23:59",
    }
    r = await pclient.put(instant, json=setup, headers=org.h)
    assert r.status_code == 200, r.text
    r = await pclient.post(f"{instant}/live", json={"live": True}, headers=org.h)
    assert r.status_code == 200, r.text

    mine = "+919800000777"  # not in DIAL_ALLOWLIST
    lead = {"name": "Ravi", "phone": mine, "consent": False}
    r = await pclient.post(f"{instant}/test-lead", json=lead, headers=org.h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "consent_missing"
    assert (await pclient.get(f"{instant}/leads", headers=org.h)).json() == []
    r = await pclient.post(f"{instant}/test-lead", json=lead | {"consent": True}, headers=org.h)
    assert r.status_code == 201 and r.json()["status"] == "scheduled", r.text

    key = (await pclient.get(instant, headers=org.h)).json()["intake_key"]
    stranger = "+919800000888"
    r = await pclient.post(f"{API}/leads/{key}", json={"phone": stranger, "consent": True})
    assert r.status_code == 202, r.text

    inner = FakeProvider()
    guard = AllowlistedProvider(inner, psettings.dial_allowlist_set, require=True)
    d = deps(app_engine, psettings, now=calling_hours() + timedelta(days=2))
    d.provider = guard
    await dispatch_once(d)
    assert sorted(x.to_e164 for x in inner.dialled) == [mine, stranger]
    leads = {
        x["phone_e164"]: x for x in (await pclient.get(f"{instant}/leads", headers=org.h)).json()
    }
    for number in (mine, stranger):
        assert leads[number]["call_status"] == "initiating" and leads[number]["reason"] == ""
