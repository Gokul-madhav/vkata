"""Phase 10, security: production settings, body limits, private data in logs, outgoing URLs,
email timing, spam and zip-bomb limits."""

from __future__ import annotations

import io
import logging
import sys
import zipfile
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.email import EmailMessage
from app.core.privacy import _Scrubbed, scrub, scrub_event
from app.core.settings import ApiSettings
from app.main import create_app
from app.modules.contacts import imports
from app.modules.integrations.signing import UnsafeUrl, check_url_shape, pinned
from app.tests.conftest import Factory
from app.tests.phase4 import API, ready_org

GOOD: dict[str, Any] = {
    "environment": "production",
    "jwt_secret": SecretStr("j" * 40),
    "internal_service_secret": SecretStr("i" * 40),
    "database_url": "postgresql+asyncpg://app_user:s3cret@db.internal:5432/vkata",
    "telephony_provider": "plivo",
    "plivo_auth_id": "MA123",
    "plivo_auth_token": SecretStr("t"),
    "dial_allowlist": "",
    "public_api_url": "https://api.example.com",
    "public_voice_ws_url": "wss://voice.example.com",
    "browser_voice_ws_url": "wss://voice.example.com",
    "web_base_url": "https://app.example.com",
    "cors_origins": "https://app.example.com",
    "google_oauth_redirect_url": "https://api.example.com/cb",
    "s3_public_endpoint_url": "",
    "s3_secret_access_key": SecretStr(""),
    "embedding_provider": "openai",
    "email_backend": "smtp",
    "smtp_host": "smtp.example.com",
    "email_from": "Vakta <no-reply@example.com>",
    "encryption_keys": SecretStr(Fernet.generate_key().decode()),
    "platform_admin_emails": "owner@example.com",
    "webhook_allow_private_urls": False,
    "record_calls_silently": False,
    "billing_self_serve_plans": False,
    "cookie_secure": True,
    "log_level": "INFO",
    "razorpay_key_id": "",
}


def _production(**over: Any) -> ApiSettings:
    return ApiSettings(_env_file=None, **(GOOD | over))


def test_good_production_settings_start() -> None:
    assert _production().environment == "production"
    keys = f"{Fernet.generate_key().decode()}, {Fernet.generate_key().decode()}"
    assert _production(encryption_keys=SecretStr(keys))
    assert _production(smtp_user="vakta", smtp_password=SecretStr("s"))
    assert _production(provider_max_concurrent=5, max_sessions_per_task=5)


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"database_url": "postgresql+asyncpg://app_user:vkata_app@db/vkata"}, "DATABASE_URL"),
        ({"database_migration_url": "postgresql+asyncpg://vkata:vkata@db/vkata"}, "DATABASE_URL"),
        ({"s3_secret_access_key": SecretStr("vkata-minio-secret")}, "S3_SECRET_ACCESS_KEY"),
        ({"public_api_url": "https://localhost:8000"}, "PUBLIC_API_URL"),
        ({"public_voice_ws_url": ""}, "PUBLIC_VOICE_WS_URL"),
        ({"browser_voice_ws_url": "ws://voice.example.com"}, "BROWSER_VOICE_WS_URL"),
        ({"web_base_url": "http://localhost:5173"}, "WEB_BASE_URL"),
        ({"google_oauth_redirect_url": "http://localhost:8000/cb"}, "GOOGLE_OAUTH_REDIRECT_URL"),
        ({"cors_origins": "*"}, "CORS_ORIGINS"),
        ({"cors_origins": "https://app.example.com,http://localhost:5173"}, "CORS_ORIGINS"),
        ({"plivo_auth_token": SecretStr("")}, "PLIVO_AUTH_TOKEN"),
        ({"encryption_keys": SecretStr("not-a-key")}, "ENCRYPTION_KEYS"),
        ({"email_from": "vkata <no-reply@vkata.local>"}, "EMAIL_FROM"),
        ({"smtp_host": ""}, "SMTP_HOST"),
        ({"platform_admin_emails": ""}, "PLATFORM_ADMIN_EMAILS"),
        ({"razorpay_key_id": "rzp_live_x"}, "RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET must"),
        (
            {"razorpay_key_id": "rzp_live_x", "razorpay_key_secret": SecretStr("s")},
            "^(?s:.*)RAZORPAY_WEBHOOK_SECRET must be set too",
        ),
        ({"razorpay_webhook_secret": SecretStr("s")}, "RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET"),
        ({"smtp_user": "vakta"}, "SMTP_PASSWORD must be set too"),
        ({"smtp_password": SecretStr("s")}, "SMTP_USER must be set too"),
        ({"provider_max_concurrent": 6, "max_sessions_per_task": 5}, "PROVIDER_MAX_CONCURRENT is"),
        (
            {
                "razorpay_key_id": "rzp_test_x",
                "razorpay_key_secret": SecretStr("s"),
                "razorpay_webhook_secret": SecretStr("s"),
            },
            "RAZORPAY_KEY_ID is a test key",
        ),
        ({"database_echo": True}, "DATABASE_ECHO"),
        ({"log_level": "DEBUG"}, "LOG_LEVEL"),
    ],
)
def test_unsafe_production_settings_are_refused(over: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _production(**over)


def test_local_defaults_still_start() -> None:
    assert ApiSettings(_env_file=None, environment="local")


def test_api_description_is_not_public_in_production(settings: ApiSettings) -> None:
    live = create_app(_production(redis_url=settings.redis_url))
    assert live.docs_url is None and live.openapi_url is None
    assert create_app(settings).openapi_url == "/api/v1/openapi.json"


# ---------- request size, headers ----------


async def test_huge_bodies_are_refused(client: httpx.AsyncClient) -> None:
    big = b"x" * (4 * 1024 * 1024 + 1)

    async def chunks() -> AsyncIterator[bytes]:  # no Content-Length
        for i in range(0, len(big), 1024 * 1024):
            yield big[i : i + 1024 * 1024]

    url = f"{API}/auth/login"
    json_type = {"content-type": "application/json"}
    r = await client.post(url, content=big, headers=json_type)
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"
    r = await client.post(url, content=chunks(), headers=json_type)
    assert r.status_code == 413, r.text


async def test_responses_forbid_content_sniffing(client: httpx.AsyncClient) -> None:
    for path in ("/health", "/api/v1/nope"):
        r = await client.get(path)
        assert r.headers.get_list("x-content-type-options") == ["nosniff"]


# ---------- private data in logs and error reports ----------


def test_scrub() -> None:
    assert scrub("call +919876543210 failed") == "call [phone] failed"
    assert scrub("Key (org, to)=(x, 9876543210) exists") == "Key (org, to)=(x, [phone]) exists"
    assert scrub("to asha.k+1@example.co.in now") == "to [email] now"
    assert scrub("POST /api/v1/leads/s3cr3tkey HTTP") == "POST /api/v1/leads/[key] HTTP"
    assert scrub("GET /book/cancel/eyJh.eyJz.a-b_c HTTP") == "GET /book/cancel/[key] HTTP"
    for harmless in (
        "0b9d7c1e-9876-4321-9abc-987654321012",
        "2026-12-22T18:25:31.123456+00:00",
        "status=200 duration_ms=12.5",
        '"timestamp": 1766400000.1234567',
    ):
        assert scrub(harmless) == harmless


def test_log_lines_are_scrubbed_with_their_traceback() -> None:
    try:
        raise ValueError("duplicate key: +919876543210")
    except ValueError:
        record = logging.LogRecord(
            "x", logging.ERROR, __file__, 1, "for %s", ("a@example.com",), sys.exc_info()
        )
    out = _Scrubbed(logging.Formatter("%(message)s")).format(record)
    assert "9876543210" not in out and "a@example.com" not in out and "[phone]" in out


def test_sentry_events_are_scrubbed() -> None:
    event = {
        "exception": {"values": [{"type": "E", "value": "no answer from +919876543210"}]},
        "request": {"url": "https://x/api", "query_string": "t=1", "headers": {"Cookie": "a"}},
        "extra": {"who": ["a@example.com"]},
        "level": 40,
    }
    out = scrub_event(event)
    assert out["exception"]["values"][0]["value"] == "no answer from [phone]"
    assert out["request"] == {"url": "https://x/api"}
    assert out["extra"]["who"] == ["[email]"] and out["level"] == 40


async def test_database_errors_hide_the_values(app_engine: AsyncEngine) -> None:
    with pytest.raises(DBAPIError) as e:
        async with app_engine.connect() as conn:
            await conn.execute(text("SELECT :v FROM nowhere"), {"v": "Asha Kumar"})
    assert "Asha Kumar" not in str(e.value)


# ---------- outgoing addresses ----------


@pytest.mark.parametrize(
    "url",
    [
        "https://100.64.1.1/x",  # carrier / VPC-internal range
        "https://[::ffff:127.0.0.1]/x",
        "https://[::ffff:10.0.0.1]/x",
        "https://169.254.169.254/latest/meta-data",
        "https://[fd00:ec2::254]/x",
    ],
)
def test_internal_addresses_are_refused(url: str) -> None:
    with pytest.raises(UnsafeUrl):
        check_url_shape(url, allow_private=False)


def test_webhook_goes_to_the_checked_address() -> None:
    url, headers, extensions = pinned("https://hooks.example.com:8443/a?b=1", "93.184.216.34")
    assert url == "https://93.184.216.34:8443/a?b=1"
    assert headers == {"Host": "hooks.example.com:8443"}
    assert extensions == {"sni_hostname": "hooks.example.com"}
    assert pinned("https://h.example/x", "2606:2800::1")[0] == "https://[2606:2800::1]/x"


# ---------- email ----------


async def test_reset_email_goes_out_after_the_answer(
    app: FastAPI, client: httpx.AsyncClient, factory: Factory
) -> None:
    """The time taken must not show whether the address has an account."""
    order: list[str] = []

    class Slow:
        async def send(self, _message: EmailMessage) -> None:
            order.append("email")

    app.state.email_sender = Slow()
    await factory.user("asha@example.com")

    async def watched(scope: Any, receive: Any, send: Any) -> None:
        async def note(message: Any) -> None:
            if message["type"] == "http.response.body" and not message.get("more_body"):
                order.append("answer")
            await send(message)

        await app(scope, receive, note)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=watched), base_url="http://test"
    ) as c:
        r = await c.post(f"{API}/auth/forgot-password", json={"email": "asha@example.com"})
    assert r.status_code == 204
    assert order == ["answer", "email"]


async def test_invitations_are_limited_per_business(
    app: FastAPI, client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    app.state.settings = settings.model_copy(update={"rate_invite_org": "2/3600"})
    org = await ready_org(client, factory)
    codes = [
        (
            await client.post(
                f"{API}/orgs/current/invitations",
                json={"email": "same@example.com", "role": "agent"},
                headers=org.h,
            )
        ).status_code
        for _ in range(3)
    ]
    assert codes == [201, 201, 429]


# ---------- files ----------


def test_excel_zip_bomb_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "MAX_XLSX_UNPACKED", 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/worksheets/sheet1.xml", b"0" * 100_000)
    with pytest.raises(imports.ImportError_, match="too large once opened"):
        imports.read_table(buf.getvalue(), "xlsx", 100)
    with pytest.raises(imports.ImportError_):
        imports.read_table(b"PK\x03\x04 not a zip", "xlsx", 100)
