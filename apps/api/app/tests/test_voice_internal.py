"""Phase 6: the call-scoped internal API the voice-engine uses during a call, the transfer XML,
recording after the spoken disclosure, and browser voice-test tickets."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import jwt
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.embeddings import FakeEmbeddings
from app.common.storage import ObjectStorage
from app.common.tasks import RecordingTaskQueue
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.main import create_app
from app.modules.campaigns.dispatcher import VOICE_DOWN_KEY, dispatch_once
from app.modules.knowledge.service import process_document
from app.modules.members.roles import Role
from app.modules.telephony.fake import FakeProvider
from app.modules.telephony.processing import START_RECORDING
from app.tests.conftest import Factory, voice_ok
from app.tests.phase4 import API, Org, as_role, contact, deps, mobile, ready_org, started
from app.tests.test_telephony import (
    HANGUP_DONE,
    TOKEN,
    PlivoLike,
    call_row,
    callback,
    count,
    drain,
)

pytestmark = pytest.mark.usefixtures("clean")
TRANSFER_TO = "+919800000555"


@pytest.fixture
def vsettings(settings: ApiSettings) -> ApiSettings:
    return settings.model_copy(
        update={
            "plivo_auth_id": "MATESTAUTHID",
            "plivo_auth_token": SecretStr(TOKEN),
            "public_api_url": "https://api.example.test",
            "public_voice_ws_url": "wss://voice.example.test",
            "answer_speak_disclosures": False,  # Phase 6: the pipeline speaks them
        }
    )


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def vapp(
    vsettings: ApiSettings,
    migrated: None,
    storage: ObjectStorage,
    tasks: RecordingTaskQueue,
    provider: FakeProvider,
) -> FastAPI:
    application = create_app(vsettings)
    application.state.storage = storage
    application.state.task_queue = tasks
    application.state.telephony = provider
    return application


@pytest.fixture
async def vclient(vapp: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with vapp.router.lifespan_context(vapp):
        await vapp.state.http.aclose()
        vapp.state.http = httpx.AsyncClient(transport=httpx.MockTransport(voice_ok))
        transport = httpx.ASGITransport(app=vapp)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


def svc(s: ApiSettings, org: uuid.UUID, call: uuid.UUID | None, **over: Any) -> dict[str, str]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": "vkata-voice-engine",
        "aud": "vkata:internal",
        "sub": "voice-engine",
        "org": str(org),
        "iat": now,
        "exp": now + 60,
    }
    if call is not None:
        claims["call"] = str(call)
    claims |= over
    token = jwt.encode(claims, s.internal_service_secret.get_secret_value(), algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


async def live_call(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    s: ApiSettings,
    *,
    handoff: bool = False,
) -> tuple[Org, uuid.UUID, str]:
    """A dialled and answered call; returns the session token from the Answer XML."""
    org = await ready_org(client, factory)
    if handoff:
        r = await client.patch(
            f"{API}/agents/{org.agent_id}",
            json={"config": {"handoff": {"enabled": True, "transfer_number": TRANSFER_TO}}},
            headers=org.h,
        )
        assert r.status_code == 200, r.text
        r = await client.post(f"{API}/agents/{org.agent_id}/publish", json={}, headers=org.h)
        assert r.status_code in (200, 201), r.text
    await contact(client, org, mobile(1))
    await started(client, org)
    dialler = PlivoLike()
    await dispatch_once(deps(app_engine, s, provider=dialler))
    call_id = dialler.dialled[0].call_id
    ids = {"CallUUID": f"plivo-{call_id.hex[:8]}", "RequestUUID": "req-1"}
    r = await callback(client, s, "answer", org.id, call_id, {**ids, "CallStatus": "in-progress"})
    assert r.status_code == 200, r.text
    token = r.text.split('extraHeaders="t=')[1].split('"')[0]
    return org, call_id, token


# ---------- session + auth ----------


async def test_voice_session_hands_over_the_agent_and_disclosures_move_to_the_pipeline(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    org, call_id, token = await live_call(vclient, factory, app_engine, vsettings)
    answer_tasks = [t for t in tasks.sent if t[0] == START_RECORDING]
    assert answer_tasks == []  # nothing recorded before the disclosure is spoken
    r = await vclient.post("/internal/v1/voice-sessions", json={"token": token})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["disclosures_spoken_by_provider"] is False
    assert body["agent"]["config"]["recording_disclosure_line"] == "This call is recorded."
    assert body["agent"]["system_prompt"].startswith("You are Asha")
    about = body["agent"]["about_call"]
    assert "from the contact list of" in about and "don't know how it got on that list" in about
    assert "About this call\n" not in body["agent"]["system_prompt"]  # it stays the same, cached

    h = svc(vsettings, org.id, call_id)
    r = await vclient.post(
        f"/internal/v1/calls/{call_id}/events", json={"type": "disclosures_spoken"}, headers=h
    )
    assert r.status_code == 200
    assert (START_RECORDING, (str(org.id), str(call_id))) in tasks.sent


async def test_call_scoped_token_must_name_this_call_and_org(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    url = f"/internal/v1/calls/{call_id}/transcript-segments"
    body: dict[str, list[Any]] = {"segments": []}
    other_org = await factory.org(await factory.user())
    for headers, code in (
        ({}, 401),
        (svc(vsettings, org.id, None), 401),  # an org-only token is not enough
        (svc(vsettings, org.id, uuid.uuid4()), 401),  # a token for another call
        (svc(vsettings, org.id, call_id, exp=int(time.time()) + 3600), 401),
        (svc(vsettings, other_org, call_id), 404),  # RLS: the call isn't in that org
        (svc(vsettings, org.id, call_id), 200),
    ):
        r = await vclient.post(url, json=body, headers=headers)
        assert r.status_code == code, (headers, r.text)


# ---------- transcript, metrics, usage ----------


async def test_transcript_metrics_and_usage_are_stored_once(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    base = f"/internal/v1/calls/{call_id}"
    segs = {
        "segments": [
            {"seq": 0, "speaker": "agent", "text": "Hello! This is Asha.", "start_ms": 0},
            {"seq": 1, "speaker": "caller", "text": "Is the pool open?", "end_ms": 5200},
        ]
    }
    assert (await vclient.post(f"{base}/transcript-segments", json=segs, headers=h)).json()[
        "stored"
    ] == 2
    # The engine retries after a timeout: same batch again, nothing duplicated.
    again = await vclient.post(f"{base}/transcript-segments", json=segs, headers=h)
    assert again.json()["stored"] == 0
    turns = {
        "turns": [
            {"turn_no": 0, "total_ms": 900},
            {"turn_no": 1, "total_ms": 1700, "llm_first_token_ms": 750},
        ]
    }
    assert (await vclient.post(f"{base}/turn-metrics", json=turns, headers=h)).json()["stored"] == 2
    done = {
        "end_reason": "completed",
        "usage": {"call_seconds": 61.5, "llm_input_tokens": 1200, "tts_characters": 340},
        "sources": {"llm": "anthropic:claude-haiku-5-5", "tts": "sarvam:bulbul:v4-flash"},
    }
    assert (await vclient.post(f"{base}/completed", json=done, headers=h)).json()["stored"] == 3
    assert (await vclient.post(f"{base}/completed", json=done, headers=h)).json()["stored"] == 0
    bad = await vclient.post(f"{base}/completed", json={"end_reason": "x"}, headers=h)
    assert bad.status_code == 422

    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert detail["end_reason"] == "completed"
    assert [s["text"] for s in detail["transcript"]] == [
        "Hello! This is Asha.",
        "Is the pool open?",
    ]
    assert [t["turn_no"] for t in detail["turn_metrics"]] == [0, 1]
    usage = {u["metric"]: (float(u["quantity"]), u["unit"], u["source"]) for u in detail["usage"]}
    assert usage["llm_input_tokens"] == (1200.0, "tokens", "anthropic:claude-haiku-5-5")
    assert usage["call_seconds"] == (61.5, "seconds", "")
    # RLS forced: rows are not visible without an org (owner engine bypasses; app role does not)
    n = await count(
        engine, "SELECT count(*) FROM call_transcript_segments WHERE call_id = :c", c=call_id
    )
    assert n == 2


# ---------- tools ----------


async def test_vendor_out_of_credits_is_its_own_end_reason(
    vclient: httpx.AsyncClient, factory: Factory, app_engine: AsyncEngine, vsettings: ApiSettings
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    base, h = f"/internal/v1/calls/{call_id}", svc(vsettings, org.id, call_id)
    detail = "Sarvam credits exhausted: add credits in the Sarvam dashboard, then call again"
    event = {"type": "error", "detail": detail}
    assert (await vclient.post(f"{base}/events", json=event, headers=h)).status_code == 200
    done = {"end_reason": "vendor_credits", "usage": {}, "sources": {}}
    assert (await vclient.post(f"{base}/completed", json=done, headers=h)).status_code == 200
    assert (await call_row(app_engine, org, call_id)).end_reason == "vendor_credits"
    redis = Redis.from_url(vsettings.redis_url)
    assert 0 < await redis.ttl(VOICE_DOWN_KEY) <= 300  # automatic calls pause
    await redis.delete(VOICE_DOWN_KEY)
    await redis.aclose()


async def test_followup_tools_create_tasks_for_the_calls_contact(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    base = f"/internal/v1/calls/{call_id}/tools"
    r = await vclient.post(f"{base}/send-information", json={"details": "Price sheet"}, headers=h)
    assert r.status_code == 200 and r.json()["kind"] == "send_information"
    r = await vclient.post(
        f"{base}/book-slot",
        json={"requested_time": "Saturday 11 am", "details": "Site visit"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["kind"] == "book_slot"
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    kinds = [(f["kind"], f["status"], f["requested_time"]) for f in detail["followups"]]
    assert kinds == [("send_information", "open", None), ("book_slot", "open", "Saturday 11 am")]


async def test_opt_out_tool_suppresses_the_number_at_once(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    r = await vclient.post(f"/internal/v1/calls/{call_id}/tools/record-opt-out", headers=h)
    assert r.status_code == 200 and r.json() == {"suppressed": True}
    sup = (await vclient.get(f"{API}/suppressions", headers=org.h)).json()
    assert [s["reason"] for s in sup["items"]] == ["opt_out"]
    contacts = (await vclient.get(f"{API}/contacts", headers=org.h)).json()
    assert contacts["items"][0]["status"] == "do_not_call"
    # Repeating it is harmless.
    r = await vclient.post(f"/internal/v1/calls/{call_id}/tools/record-opt-out", headers=h)
    assert r.status_code == 200


async def test_retrieve_tool_is_scoped_to_the_calls_agent(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    r = await vclient.post(
        f"/internal/v1/calls/{call_id}/tools/retrieve-knowledge",
        json={"query": "pool timings"},
        headers=svc(vsettings, org.id, call_id),
    )
    assert r.status_code == 200 and r.json() == {"items": []}  # this agent has no documents


async def test_a_call_searches_with_the_callers_own_words_too(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    faq = await vclient.post(
        f"{API}/agents/{org.agent_id}/knowledge/faqs",
        json={"question": "Pool timings?", "answer": "ఉదయం ఆరు నుండి"},
        headers=org.h,
    )
    await process_document(
        create_sessionmaker(app_engine),
        storage,
        embedder,
        vsettings,
        organization_id=org.id,
        document_id=uuid.UUID(faq.json()["id"]),
    )
    for url, h in (
        (f"/internal/v1/calls/{call_id}/tools/retrieve-knowledge", svc(vsettings, org.id, call_id)),
        (f"/internal/v1/agents/{org.agent_id}/test-retrieve", svc(vsettings, org.id, None)),
    ):
        both = await vclient.post(url, json={"query": "xyz", "also": "pool timings"}, headers=h)
        assert both.status_code == 200 and both.json()["items"][0]["score"] > 0.3
        # Without the second query (an older voice engine) it works; a fact in an Indian script
        # is given although it scores low.
        old = await vclient.post(url, json={"query": "xyz"}, headers=h)
        assert old.status_code == 200 and old.json()["items"][0]["score"] < 0.2


async def test_transfer_without_handoff_becomes_a_callback_task(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
    provider: FakeProvider,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    r = await vclient.post(
        f"/internal/v1/calls/{call_id}/tools/transfer-to-human",
        json={"reason": "wants the manager"},
        headers=svc(vsettings, org.id, call_id),
    )
    assert r.status_code == 200
    assert r.json()["transferred"] is False and r.json()["followup_id"]
    assert provider.transfers == []
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert [f["kind"] for f in detail["followups"]] == ["human_callback"]


async def test_transfer_moves_the_call_to_a_dial_of_the_handoff_number(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
    provider: FakeProvider,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings, handoff=True)
    r = await vclient.post(
        f"/internal/v1/calls/{call_id}/tools/transfer-to-human",
        json={"reason": "asked for a person"},
        headers=svc(vsettings, org.id, call_id),
    )
    assert r.status_code == 200 and r.json()["transferred"] is True, r.text
    ((_, xml_url, to),) = provider.transfers
    assert to == TRANSFER_TO and "/transfer?o=" in xml_url
    assert (await call_row(app_engine, org, call_id)).end_reason == "transferred"

    # Plivo then fetches the XML: signed -> <Dial>; forged signature -> 403.
    xml = await callback(vclient, vsettings, "transfer", org.id, call_id, {"CallUUID": "x"})
    assert xml.status_code == 200
    assert f"<Number>{TRANSFER_TO}</Number>" in xml.text and "<Dial " in xml.text
    assert 'timeout="30"' in xml.text and "callerId=" in xml.text
    forged = await callback(
        vclient, vsettings, "transfer", org.id, call_id, {"CallUUID": "x"}, token="wrong-token"
    )
    assert forged.status_code == 403


# ---------- browser voice test ----------


async def test_voice_test_ticket_is_single_use_and_manager_only(
    vclient: httpx.AsyncClient, factory: Factory, vsettings: ApiSettings
) -> None:
    org = await ready_org(vclient, factory)
    url = f"{API}/agents/{org.agent_id}/test/voice-session"
    viewer = await as_role(factory, org, Role.VIEWER)
    assert (await vclient.post(url, json={}, headers=viewer)).status_code == 403
    r = await vclient.post(url, json={}, headers=org.h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ws_url"] == "ws://localhost:8001" and body["expires_in_s"] == 60
    claim = await vclient.post("/internal/v1/test-sessions/claim", json={"ticket": body["ticket"]})
    assert claim.status_code == 200
    data = claim.json()
    assert data["agent_id"] == org.agent_id and data["organization_id"] == str(org.id)
    assert data["agent_version_id"] is None and data["system_prompt"].startswith("You are Asha")
    again = await vclient.post("/internal/v1/test-sessions/claim", json={"ticket": body["ticket"]})
    assert again.status_code == 401

    # Knowledge for the test session: only this org's agent.
    q = {"query": "pool"}
    ok = await vclient.post(
        f"/internal/v1/agents/{org.agent_id}/test-retrieve",
        json=q,
        headers=svc(vsettings, org.id, None),
    )
    assert ok.status_code == 200
    other = await factory.org(await factory.user())
    no = await vclient.post(
        f"/internal/v1/agents/{org.agent_id}/test-retrieve",
        json=q,
        headers=svc(vsettings, other, None),
    )
    assert no.status_code == 404


# ---------- erasure ----------


async def test_erasure_blanks_transcripts_and_followups(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    base = f"/internal/v1/calls/{call_id}"
    await vclient.post(
        f"{base}/transcript-segments",
        json={"segments": [{"seq": 0, "speaker": "caller", "text": "My name is Ravi."}]},
        headers=h,
    )
    await vclient.post(
        f"{base}/tools/send-information", json={"details": "Ravi's brochure"}, headers=h
    )
    contact_id = (await vclient.get(f"{API}/contacts", headers=org.h)).json()["items"][0]["id"]
    r = await vclient.post(f"{API}/contacts/{contact_id}/erase", headers=org.h)
    assert r.status_code in (200, 204), r.text
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert [s["text"] for s in detail["transcript"]] == ["[erased]"]
    assert [(f["details"], f["status"]) for f in detail["followups"]] == [("[erased]", "cancelled")]


# ---------- reliability audit 2026-12-11 (C1) ----------


async def test_opt_out_end_reason_suppresses_the_number_if_the_tool_never_got_through(
    vclient: httpx.AsyncClient,
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    vsettings: ApiSettings,
) -> None:
    org, call_id, _token = await live_call(vclient, factory, app_engine, vsettings)
    h = svc(vsettings, org.id, call_id)
    done = {"end_reason": "opt_out"}
    r = await vclient.post(f"/internal/v1/calls/{call_id}/completed", json=done, headers=h)
    assert r.status_code == 200, r.text
    assert await count(engine, "SELECT count(*) FROM suppression_list") == 1
    # Repeated (the engine retries /completed): still one entry, no second audit row.
    audits = await count(engine, "SELECT count(*) FROM audit_logs")
    r = await vclient.post(f"/internal/v1/calls/{call_id}/completed", json=done, headers=h)
    assert r.status_code == 200
    assert await count(engine, "SELECT count(*) FROM suppression_list") == 1
    assert await count(engine, "SELECT count(*) FROM audit_logs") == audits


async def test_voice_engine_restart_ends_the_call_and_frees_its_line(
    vclient: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    engine: AsyncEngine,
    tasks: RecordingTaskQueue,
    vsettings: ApiSettings,
) -> None:
    """What the voice engine sends when it is stopped in a conversation (its own test_shutdown.py),
    then the phone company's hangup because the audio stream closed."""
    org, call_id, _ = await live_call(vclient, factory, app_engine, vsettings)
    assert await count(engine, "SELECT count(*) FROM call_slots") == 1
    h = svc(vsettings, org.id, call_id)
    base = f"/internal/v1/calls/{call_id}"
    lines = [("agent", "Hi!"), ("caller", "Is the flat still free?"), ("agent", "Goodbye!")]
    segs = [{"seq": i, "speaker": who, "text": text} for i, (who, text) in enumerate(lines)]
    await vclient.post(f"{base}/transcript-segments", json={"segments": segs}, headers=h)
    done = {"end_reason": "shutdown", "usage": {"call_seconds": 12.0}}
    assert (await vclient.post(f"{base}/completed", json=done, headers=h)).status_code == 200
    ids = {"CallUUID": f"plivo-{call_id.hex[:8]}", "RequestUUID": "req-1"}
    r = await callback(vclient, vsettings, "hangup", org.id, call_id, {**HANGUP_DONE, **ids})
    assert r.status_code == 200, r.text
    await drain(tasks, app_engine, vsettings, org)

    call = await call_row(app_engine, org, call_id)
    assert (call.status, call.end_reason) == ("completed", "shutdown")
    # The agent said that the team gets back to them: there is one task for it, not two.
    assert (await vclient.post(f"{base}/completed", json=done, headers=h)).status_code == 200
    tasks_open = (await vclient.get(f"{API}/followups", headers=org.h)).json()["items"]
    assert [(t["kind"], t["call_id"]) for t in tasks_open] == [("human_callback", str(call_id))]
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0  # the line is free again
    billing = (await vclient.get(f"{API}/billing", headers=org.h)).json()
    assert billing["concurrent_calls"]["used"] == 0
    detail = (await vclient.get(f"{API}/calls/{call_id}", headers=org.h)).json()
    assert [(s["speaker"], s["text"]) for s in detail["transcript"]] == lines
