from __future__ import annotations

from collections.abc import AsyncIterator, Callable

import httpx
from fastapi import FastAPI

from app.tests.conftest import VoiceHandler

MakeClient = Callable[[FastAPI, VoiceHandler], AsyncIterator[httpx.AsyncClient]]


async def test_status_ok_when_api_and_voice_engine_are_ready(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/system/status")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    names = {s["name"]: s for s in body["services"]}
    assert names["api"]["status"] == "ok"
    assert names["voice-engine"]["status"] == "ok"
    assert names["voice-engine"]["version"] == "t"


async def test_status_degraded_when_voice_engine_unreachable(
    app: FastAPI, make_client: MakeClient
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async for c in make_client(app, down):
        body = (await c.get("/api/v1/system/status")).json()
    voice = next(s for s in body["services"] if s["name"] == "voice-engine")
    assert body["status"] == "degraded"
    assert voice["status"] == "error"
    assert voice["detail"] == "ConnectError"


async def test_status_degraded_when_voice_engine_draining(
    app: FastAPI, make_client: MakeClient
) -> None:
    def draining(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "service": "v", "version": "t"})
        return httpx.Response(
            503,
            json={
                "status": "error",
                "service": "voice-engine",
                "checks": [{"name": "sessions", "status": "error", "detail": "draining"}],
            },
        )

    async for c in make_client(app, draining):
        body = (await c.get("/api/v1/system/status")).json()
    voice = next(s for s in body["services"] if s["name"] == "voice-engine")
    assert voice["status"] == "error"
    assert voice["checks"][0]["detail"] == "draining"
