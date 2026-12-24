from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.main import create_app
from app.tests.conftest import VoiceHandler, voice_ok
from shared_schemas.health import SLOW_HEARTBEAT_KEY, WORKER_HEARTBEAT_KEY

MakeClient = Callable[[FastAPI, VoiceHandler], AsyncIterator[httpx.AsyncClient]]


async def test_health_is_ok(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["service"] == "api"
    assert body["version"]


async def test_ready_checks_postgres_and_redis(client: httpx.AsyncClient) -> None:
    r = await client.get("/ready")
    assert r.status_code == 200, r.text
    checks = {c["name"]: c for c in r.json()["checks"]}
    assert checks["postgres"]["status"] == "ok"
    assert checks["redis"]["status"] == "ok"


async def test_ready_is_503_when_redis_is_down(
    settings: ApiSettings, migrated: None, make_client: MakeClient
) -> None:
    broken = settings.model_copy(update={"redis_url": "redis://127.0.0.1:1/0"})
    async for c in make_client(create_app(broken), voice_ok):
        r = await c.get("/ready")
    assert r.status_code == 503
    checks = {x["name"]: x for x in r.json()["checks"]}
    assert checks["redis"]["status"] == "error"
    assert checks["redis"]["detail"]  # error class only
    assert checks["postgres"]["status"] == "ok"


async def test_health_all_needs_a_fresh_heartbeat_and_the_voice_engine(
    app: FastAPI, make_client: MakeClient
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async for c in make_client(app, voice_ok):
        redis = app.state.redis
        await redis.set(SLOW_HEARTBEAT_KEY, int(time.time()) - 1800)  # busy with long jobs
        await redis.delete(WORKER_HEARTBEAT_KEY)
        never = await c.get("/health/all")
        await redis.set(WORKER_HEARTBEAT_KEY, int(time.time()) - 60)
        fine = await c.get("/health/all")
        head = await c.head("/health/all")
        await redis.set(WORKER_HEARTBEAT_KEY, int(time.time()) - 600)
        old = await c.get("/health/all")
        ready = await c.get("/ready")
        await redis.set(WORKER_HEARTBEAT_KEY, int(time.time()))
        await redis.set(SLOW_HEARTBEAT_KEY, int(time.time()) - 4000)
        slow_gone = await c.get("/health/all")
        await redis.set(SLOW_HEARTBEAT_KEY, int(time.time()))
    assert (fine.status_code, fine.json()) == (200, {"status": "ok"})
    assert head.status_code == 200
    # Only yes or no: what is down is nobody else's business.
    assert (never.status_code, never.json()) == (503, {"status": "error"})
    assert (old.status_code, old.json()) == (503, {"status": "error"})
    assert slow_gone.status_code == 503
    assert ready.status_code == 200  # the containers' own check does not look at the others
    async for c in make_client(app, down):
        no_voice = await c.get("/health/all")
        ready = await c.get("/ready")
        await app.state.redis.delete(WORKER_HEARTBEAT_KEY, SLOW_HEARTBEAT_KEY)
    assert (no_voice.status_code, no_voice.json()) == (503, {"status": "error"})
    assert ready.status_code == 200


async def test_request_id_is_generated_and_echoed(client: httpx.AsyncClient) -> None:
    generated = (await client.get("/health")).headers["x-request-id"]
    assert len(generated) == 32
    kept = await client.get("/health", headers={"X-Request-ID": "trace-abc-12345"})
    assert kept.headers["x-request-id"] == "trace-abc-12345"


async def test_malformed_request_id_is_replaced(client: httpx.AsyncClient) -> None:
    r = await client.get("/health", headers={"X-Request-ID": "bad id with spaces!"})
    assert r.headers["x-request-id"] != "bad id with spaces!"


async def test_unknown_route_uses_error_envelope(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-envelope-1"})
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "not_found", "message": "Not Found", "request_id": "req-envelope-1"}
    }


class _Body(BaseModel):
    n: int


@pytest.fixture
def app_with_test_routes(settings: ApiSettings, migrated: None) -> FastAPI:
    app = create_app(settings)

    @app.post("/_test/validate")
    async def validate(body: _Body) -> dict[str, int]:
        return {"n": body.n}

    @app.get("/_test/app-error")
    async def app_error() -> None:
        raise AppError("quota_exceeded", "Monthly minutes used up", 409, {"limit": 100})

    @app.get("/_test/crash")
    async def crash() -> None:
        raise RuntimeError("secret internal detail")

    return app


async def test_validation_and_app_errors_use_envelope(
    app_with_test_routes: FastAPI, make_client: MakeClient
) -> None:
    async for c in make_client(app_with_test_routes, voice_ok):
        invalid = await c.post("/_test/validate", json={"n": "not a number"})
        app_err = await c.get("/_test/app-error")
    assert invalid.status_code == 422
    err = invalid.json()["error"]
    assert err["code"] == "validation_error"
    assert err["details"][0]["loc"] == ["body", "n"]
    assert app_err.status_code == 409
    assert app_err.json()["error"]["details"] == {"limit": 100}


async def test_unhandled_error_hides_internals(app_with_test_routes: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app_with_test_routes, raise_app_exceptions=False)
    async with (
        app_with_test_routes.router.lifespan_context(app_with_test_routes),
        httpx.AsyncClient(transport=transport, base_url="http://test") as c,
    ):
        r = await c.get("/_test/crash")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "secret" not in r.text


async def test_openapi_is_served_under_v1(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/docs")).status_code == 200
    spec = (await client.get("/api/v1/openapi.json")).json()
    assert "/api/v1/system/status" in spec["paths"]


async def test_cors_allows_configured_origin_only(client: httpx.AsyncClient) -> None:
    headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    ok = await client.options("/health", headers=headers)
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    bad = await client.options("/health", headers={**headers, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers
