"""Incoming calls: a number answered by an agent, Plivo's Answer/Hangup URLs for incoming
calls (signature, tenant lookup, refusals), and the Plivo Application sync."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.tasks import RecordingTaskQueue
from app.core.settings import ApiSettings
from app.modules.telephony.plivo import inbound_app
from app.modules.telephony.plivo.signature import compute_signature
from app.tests.conftest import Factory
from app.tests.phase4 import API, Org, ready_org
from app.tests.test_telephony import TOKEN, drain, papp, pclient, psettings  # noqa: F401

pytestmark = pytest.mark.usefixtures("clean")

CALLER = "+919812345670"
ANSWER = "/api/v1/telephony/plivo/inbound/answer"
HANGUP = "/api/v1/telephony/plivo/inbound/hangup"


async def count(engine: AsyncEngine, sql: str, **params: Any) -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text(sql), params)).scalar_one())


async def plivo(
    client: httpx.AsyncClient,
    s: ApiSettings,
    path: str,
    form: dict[str, str],
    *,
    token: str = TOKEN,
) -> httpx.Response:
    url = s.public_api_url + path
    nonce = uuid.uuid4().hex[:12]
    sig = compute_signature(token, "POST", url, nonce, form)
    return await client.post(
        path, data=form, headers={"X-Plivo-Signature-V3": sig, "X-Plivo-Signature-V3-Nonce": nonce}
    )


def ring(number: str, call_uuid: str | None = None, caller: str = CALLER) -> dict[str, str]:
    return {
        "CallUUID": call_uuid or str(uuid.uuid4()),
        "From": caller.lstrip("+"),
        "To": number.lstrip("+"),
        "Direction": "inbound",
        "CallStatus": "ringing",
    }


async def answering_org(client: httpx.AsyncClient, factory: Factory) -> tuple[Org, str]:
    org = await ready_org(client, factory)
    r = await client.put(
        f"{API}/agents/{org.agent_id}/inbound",
        json={"phone_number_ids": [org.number_id]},
        headers=org.h,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["answering"]) == 1 and body["test_mode"] is True
    return org, body["answering"][0]


async def test_incoming_call_is_answered_by_the_agent(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
    app_engine: AsyncEngine,
    tasks: RecordingTaskQueue,
) -> None:
    org, number = await answering_org(pclient, factory)
    form = ring(number)
    r = await plivo(pclient, psettings, ANSWER, form)
    assert r.status_code == 200, r.text
    assert "<Stream" in r.text and "wss://voice.example.test/ws/plivo" in r.text
    # It rings 3 seconds before the agent picks up: <Wait> comes first.
    assert r.text.index('<Wait length="3" />') < r.text.index("<Stream")
    assert (
        await count(
            engine,
            "SELECT count(*) FROM calls WHERE direction = 'inbound' AND status = 'answered' "
            "AND to_e164 = :c AND from_e164 = :n AND contact_id IS NOT NULL",
            c=CALLER,
            n=number,
        )
        == 1
    )
    assert await count(engine, "SELECT count(*) FROM call_slots") == 1
    # The caller is now a contact.
    assert await count(engine, "SELECT count(*) FROM contacts WHERE source = 'inbound'") == 1

    # Plivo asks again for the same call: same answer (no second ring), no second call.
    r = await plivo(pclient, psettings, ANSWER, form)
    assert "<Stream" in r.text and "<Wait" not in r.text
    assert await count(engine, "SELECT count(*) FROM calls") == 1

    # It shows in the call list as incoming.
    r = await pclient.get(f"{API}/calls?direction=inbound", headers=org.h)
    items = r.json()["items"]
    assert len(items) == 1 and items[0]["direction"] == "inbound"
    assert items[0]["to_masked"].endswith("670")

    # Hangup on the Application's Hangup URL ends it like any call.
    hang = {
        **form,
        "CallStatus": "completed",
        "HangupCause": "NORMAL_CLEARING",
        "HangupCauseName": "Normal Hangup",
        "Duration": "42",
        "BillDuration": "60",
    }
    r = await plivo(pclient, psettings, HANGUP, hang)
    assert r.status_code == 200
    await drain(tasks, app_engine, psettings, org)
    assert await count(engine, "SELECT count(*) FROM calls WHERE status = 'completed'") == 1
    assert await count(engine, "SELECT count(*) FROM call_slots") == 0
    assert await count(engine, "SELECT count(*) FROM analysis_queue") == 1


async def test_refusals(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
) -> None:
    org, number = await answering_org(pclient, factory)
    # A forged request.
    r = await plivo(pclient, psettings, ANSWER, ring(number), token="wrong-token-123456789")
    assert r.status_code == 403
    # A number nobody answers.
    r = await plivo(pclient, psettings, ANSWER, ring("+911600000001"))
    assert r.status_code == 200 and "<Hangup" in r.text and "not taking calls" in r.text
    # The number is switched off: it stops answering.
    r = await pclient.patch(
        f"{API}/phone-numbers/{org.number_id}", json={"status": "inactive"}, headers=org.h
    )
    assert r.status_code == 200, r.text
    r = await plivo(pclient, psettings, ANSWER, ring(number))
    assert "not taking calls" in r.text
    assert await count(engine, "SELECT count(*) FROM calls") == 0


async def test_unpublished_or_deleted_agent_does_not_answer(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
) -> None:
    org, number = await answering_org(pclient, factory)
    r = await pclient.post(
        f"{API}/agents", json={"name": "Draft only", "config": {}}, headers=org.h
    )
    draft = r.json()["id"]
    r = await pclient.put(
        f"{API}/agents/{draft}/inbound", json={"phone_number_ids": [org.number_id]}, headers=org.h
    )
    assert r.status_code == 200
    # The number moved to the draft agent: the first agent answers nothing now.
    r = await pclient.get(f"{API}/agents/{org.agent_id}/inbound", headers=org.h)
    assert r.json()["answering"] == []
    assert r.json()["numbers"][0]["answered_by_name"] == "Draft only"
    r = await plivo(pclient, psettings, ANSWER, ring(number))
    assert "not taking calls" in r.text  # not published
    r = await pclient.delete(f"{API}/agents/{draft}", headers=org.h)
    assert r.status_code == 204
    assert await count(engine, "SELECT count(*) FROM inbound_routes") == 0
    assert await count(engine, "SELECT count(*) FROM calls") == 0


async def test_same_caller_already_on_a_call(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
) -> None:
    _, number = await answering_org(pclient, factory)
    r = await plivo(pclient, psettings, ANSWER, ring(number))
    assert "<Stream" in r.text
    r = await plivo(pclient, psettings, ANSWER, ring(number))  # a second call, same person
    assert "already on a call" in r.text
    assert await count(engine, "SELECT count(*) FROM calls") == 1


async def test_hidden_caller_id_is_answered(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
) -> None:
    _, number = await answering_org(pclient, factory)
    r = await plivo(pclient, psettings, ANSWER, ring(number, caller="anonymous"))
    assert "<Stream" in r.text
    assert (
        await count(
            engine, "SELECT count(*) FROM calls WHERE to_e164 IS NULL AND contact_id IS NULL"
        )
        == 1
    )


async def test_other_org_cannot_assign_numbers(
    pclient: httpx.AsyncClient,  # noqa: F811
    factory: Factory,
) -> None:
    org, _ = await answering_org(pclient, factory)
    other = await ready_org(pclient, factory)
    r = await pclient.put(
        f"{API}/agents/{other.agent_id}/inbound",
        json={"phone_number_ids": [org.number_id]},
        headers=other.h,
    )
    assert r.status_code == 404
    r = await pclient.get(f"{API}/agents/{org.agent_id}/inbound", headers=other.h)
    assert r.status_code == 404


async def test_plivo_application_sync(settings: ApiSettings) -> None:
    s = settings.model_copy(
        update={
            "telephony_provider": "plivo",
            "plivo_auth_id": "MATEST",
            "plivo_auth_token": SecretStr(TOKEN),
            "public_api_url": "https://abc.example.test",
        }
    )
    seen: list[tuple[str, str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        seen.append((request.method, request.url.path, body))
        if request.method == "GET":
            return httpx.Response(200, json={"objects": [{"app_name": "other", "app_id": "1"}]})
        if request.url.path.endswith("/Application/"):
            return httpx.Response(201, json={"app_id": "APP9"})
        if "919800000999" in request.url.path:
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(202, json={"message": "changed"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result = await inbound_app.sync(s, ["+919800000111", "+919800000999"], client=http)
    created = next(b for m, p, b in seen if m == "POST" and p.endswith("/Application/"))
    assert created["answer_url"] == "https://abc.example.test" + ANSWER
    assert created["hangup_url"] == "https://abc.example.test" + HANGUP
    assert result.linked == ["+919800000111"]
    assert "+919800000999" in result.failed and not result.ok
    linked = [b for m, p, b in seen if p.endswith("/Number/919800000111/")]
    assert linked == [{"app_id": "APP9"}]


async def test_callback_for_an_incoming_call_explains_why_not(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    engine: AsyncEngine,
) -> None:
    org, number = await answering_org(pclient, factory)
    await plivo(pclient, psettings, ANSWER, ring(number))
    task_id = uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO followup_tasks (id, organization_id, call_id, contact_id, kind, "
                "status, details, source) SELECT :t, organization_id, id, contact_id, "
                "'callback', 'open', 'call me tomorrow', 'voice_agent' FROM calls"
            ),
            {"t": task_id},
        )
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    r = await pclient.post(
        f"{API}/followups/{task_id}/callback", json={"at": tomorrow}, headers=org.h
    )
    assert r.status_code == 422, r.text
    assert "Incoming calls" in r.json()["error"]["message"]


async def test_incoming_call_has_its_own_greeting_and_records_after_ringing(
    pclient: httpx.AsyncClient,  # noqa: F811
    psettings: ApiSettings,  # noqa: F811
    factory: Factory,
    tasks: RecordingTaskQueue,
) -> None:
    org, number = await answering_org(pclient, factory)
    r = await plivo(pclient, psettings, ANSWER, ring(number))
    token = r.text.split('extraHeaders="t=')[1].split('"')[0]
    # Not picked up yet while it rings: recording waits for the voice stream.
    assert not [t for t in tasks.sent if t[0] == "telephony.start_recording"]
    r = await pclient.post("/internal/v1/voice-sessions", json={"token": token})
    assert r.status_code == 200, r.text
    agent = r.json()["agent"]
    # No incoming greeting written: the default "thanks for calling", not the outgoing one.
    assert agent["config"]["greeting"].startswith("Hello, thank you for calling")
    assert "This is an incoming call" in agent["system_prompt"]
    assert "Hello! This is Asha from Sunrise Homes." not in agent["system_prompt"]
    assert [t for t in tasks.sent if t[0] == "telephony.start_recording"]

    # The agent's own incoming greeting wins.
    r = await pclient.patch(
        f"{API}/agents/{org.agent_id}",
        json={"config": {"inbound_greeting": "Sunrise Homes, Asha speaking. How can I help?"}},
        headers=org.h,
    )
    assert r.status_code == 200, r.text
    r = await pclient.post(f"{API}/agents/{org.agent_id}/publish", json={}, headers=org.h)
    assert r.status_code in (200, 201), r.text
    r = await plivo(pclient, psettings, ANSWER, ring(number, caller="+919812345671"))
    token = r.text.split('extraHeaders="t=')[1].split('"')[0]
    r = await pclient.post("/internal/v1/voice-sessions", json={"token": token})
    assert (
        r.json()["agent"]["config"]["greeting"] == "Sunrise Homes, Asha speaking. How can I help?"
    )
