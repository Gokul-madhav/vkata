from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from voice_engine import plivo_stream
from voice_engine.api_client import ApiClientError, InternalApiClient
from voice_engine.main import WS_ERROR, WS_POLICY, create_app
from voice_engine.sessions.registry import CapacityError, SessionRegistry, drain
from voice_engine.settings import VoiceSettings


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(VoiceSettings(environment="test", max_sessions_per_task=2)))


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["service"] == "voice-engine"


def test_ready_reports_pipecat_and_capacity(client: TestClient) -> None:
    r = client.get("/ready")
    assert r.status_code == 200
    checks = {c["name"]: c for c in r.json()["checks"]}
    assert checks["pipecat"]["detail"] == "1.17.0"
    assert checks["sessions"]["detail"] == "0/2"


def test_ready_is_503_while_draining(client: TestClient) -> None:
    client.app.state.registry.start_draining()  # type: ignore[attr-defined]
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["checks"][1]["detail"] == "draining"


ORG_ID = "6f1c0e8e-1111-4c4c-9a9a-000000000001"
CALL_ID = "6f1c0e8e-2222-4c4c-9a9a-000000000002"
AGENT = {
    "organization_id": ORG_ID,
    "agent_id": "6f1c0e8e-3333-4c4c-9a9a-000000000003",
    "agent_version_id": "6f1c0e8e-4444-4c4c-9a9a-000000000004",
    "name": "Asha",
    "system_prompt": "You are Asha.",
    "config": {"languages": ["en-IN"], "greeting": "Hi!"},
}

START = {
    "event": "start",
    "sequenceNumber": 1,
    "start": {
        "callId": "plivo-call-1",
        "streamId": "stream-1",
        "accountId": "MA1",
        "tracks": ["inbound"],
        "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000},
    },
    "extra_headers": "t=TOKEN123",
}


def test_ws_plivo_without_a_session_token_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plivo_stream, "START_TIMEOUT_S", 0.2)
    with client.websocket_connect("/ws/plivo") as ws, pytest.raises(WebSocketDisconnect) as e:
        ws.send_text(json.dumps({**START, "extra_headers": ""}))
        ws.receive_text()
    assert e.value.code == WS_POLICY


def test_ws_plivo_without_vendor_keys_closes_and_reports_technical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}
    posted: list[tuple[str, dict[str, Any] | None]] = []

    async def open_session(self: Any, token: str, **kw: Any) -> dict[str, Any]:
        seen.update(token=token, **kw)
        return {
            "call_id": CALL_ID,
            "organization_id": ORG_ID,
            "agent": AGENT,
            "disclosures_spoken_by_provider": False,
        }

    async def call(self: Any, method: str, path: str, org: Any, body: Any = None, **kw: Any) -> Any:
        posted.append((path, body))
        return {}

    monkeypatch.setattr(InternalApiClient, "open_voice_session", open_session)
    monkeypatch.setattr(InternalApiClient, "_call", call)
    client = TestClient(create_app(VoiceSettings(environment="test")))  # no SARVAM_API_KEY
    with client.websocket_connect("/ws/plivo") as ws:
        ws.send_text(json.dumps(START))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert seen == {
        "token": "TOKEN123",
        "stream_id": "stream-1",
        "provider_call_id": "plivo-call-1",
    }
    assert e.value.code == WS_ERROR
    paths = [p for p, _ in posted]
    assert paths == [
        f"/internal/v1/calls/{CALL_ID}/events",
        f"/internal/v1/calls/{CALL_ID}/completed",
    ]
    assert posted[1][1] is not None and posted[1][1]["end_reason"] == "technical"


def test_browser_test_refuses_foreign_origins_and_bad_tickets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def refuse(self: Any, ticket: str) -> dict[str, Any]:
        raise ApiClientError("api returned HTTP 401", 401)

    monkeypatch.setattr(InternalApiClient, "claim_test_session", refuse)
    client = TestClient(create_app(VoiceSettings(environment="test")))
    for headers in ({"origin": "https://evil.example"}, {}):
        with (
            pytest.raises(WebSocketDisconnect) as e,
            client.websocket_connect("/ws/browser-test?ticket=x", headers=headers) as ws,
        ):
            ws.receive_text()
        assert e.value.code == WS_POLICY
    for origin in ("http://localhost:5173", "http://localhost:5174"):  # both web apps connect
        with (
            client.websocket_connect(
                "/ws/browser-test?ticket=" + "t" * 40, headers={"origin": origin}
            ) as ws,
            pytest.raises(WebSocketDisconnect) as e,
        ):
            ws.receive_text()
        assert e.value.code == WS_POLICY


def test_ws_plivo_refused_session_closes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(self: Any, token: str, **kw: Any) -> dict[str, Any]:
        raise ApiClientError("api returned HTTP 401", 401)

    monkeypatch.setattr(InternalApiClient, "open_voice_session", refuse)
    with client.websocket_connect("/ws/plivo") as ws, pytest.raises(WebSocketDisconnect) as e:
        ws.send_text(json.dumps(START))
        ws.receive_text()
    assert e.value.code == WS_POLICY


def test_extra_headers_accept_both_separators() -> None:
    assert plivo_stream.parse_extra_headers("a=1;t=X") == {"a": "1", "t": "X"}
    assert plivo_stream.parse_extra_headers("t=X,a=1") == {"t": "X", "a": "1"}
    assert plivo_stream.parse_extra_headers(None) == {}
    start = plivo_stream.parse_start(START)
    assert start is not None and start.token == "TOKEN123" and start.sample_rate == 8000
    assert plivo_stream.parse_start({"event": "media"}) is None


@pytest.mark.parametrize(
    "extra",
    [
        "X-PH-t=TOK9",  # Plivo's X-PH- prefix (seen on the stream callback of a real call)
        "x-ph-t=TOK9;a=1",
        {"X-PH-t": "TOK9"},
        '{"X-PH-t": "TOK9"}',  # a JSON string
        '{"t":"TOK9"}',
        "t:TOK9",
        "{X-PH-t=TOK9}",  # the exact form a real Plivo call sent (2026-12-02)
        "{X-PH-t=TOK9, X-PH-a=1}",
    ],
)
def test_session_token_found_in_every_header_form(extra: object) -> None:
    msg = {**START, "extra_headers": extra}
    start = plivo_stream.parse_start(msg)
    assert start is not None and start.token == "TOK9"


def test_token_nested_in_start_and_described_without_values() -> None:
    inner = dict(START["start"])  # type: ignore[call-overload]
    msg = {"event": "start", "start": {**inner, "extraHeaders": "X-PH-t=TOK9"}}
    assert (s := plivo_stream.parse_start(msg)) is not None and s.token == "TOK9"
    shape = plivo_stream.describe({**START, "extra_headers": "X-PH-t=SECRET"})
    assert shape["header_names"] == ["x-ph-t"] and "SECRET" not in json.dumps(shape)


async def test_registry_enforces_capacity_and_draining() -> None:
    reg = SessionRegistry(max_sessions=1)
    async with reg.session("a"):
        assert reg.active == 1
        assert not reg.accepting
        with pytest.raises(CapacityError):
            async with reg.session("b"):
                pass
    assert reg.active == 0
    reg.start_draining()
    with pytest.raises(CapacityError, match="draining"):
        async with reg.session("c"):
            pass


async def test_registry_releases_slot_on_error() -> None:
    reg = SessionRegistry(max_sessions=1)
    with pytest.raises(RuntimeError):
        async with reg.session("a"):
            raise RuntimeError("pipeline crashed")
    assert reg.active == 0
    await asyncio.sleep(0)


async def test_drain_waits_for_sessions_then_forces_the_rest() -> None:
    reg = SessionRegistry(max_sessions=2)
    force = asyncio.Event()

    async def short() -> None:
        async with reg.session("short"):
            await asyncio.sleep(0.05)

    task = asyncio.create_task(short())
    await asyncio.sleep(0)
    assert await drain(reg, timeout_s=1, force_end=force, poll_s=0.01)
    assert not force.is_set() and reg.draining
    await task

    reg2 = SessionRegistry(max_sessions=2)
    force2 = asyncio.Event()

    async def stubborn() -> None:
        async with reg2.session("long"):
            await force2.wait()  # ends only when told to (says goodbye in real life)

    task2 = asyncio.create_task(stubborn())
    await asyncio.sleep(0)
    assert await drain(reg2, timeout_s=0.05, force_end=force2, grace_s=1, poll_s=0.01)
    assert force2.is_set()
    await task2
