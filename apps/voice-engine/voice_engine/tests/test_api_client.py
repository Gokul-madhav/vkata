from __future__ import annotations

import uuid

import httpx
import jwt
import pytest
from pydantic import SecretStr

from voice_engine.api_client import (
    AUDIENCE,
    ISSUER,
    ApiClientError,
    InternalApiClient,
    service_token,
)
from voice_engine.settings import VoiceSettings

SECRET = "s" * 48
ORG = uuid.UUID("7d4c1a5e-0000-4000-8000-000000000001")
VERSION = uuid.UUID("7d4c1a5e-0000-4000-8000-000000000002")


def test_service_token_claims() -> None:
    claims = jwt.decode(
        service_token(SECRET, ORG, now=1_000_000),
        SECRET,
        algorithms=["HS256"],
        audience=AUDIENCE,
        issuer=ISSUER,
        options={"verify_exp": False},
    )
    assert claims["org"] == str(ORG)
    assert claims["exp"] - claims["iat"] == 60


def client(handler: httpx.MockTransport) -> InternalApiClient:
    settings = VoiceSettings(environment="test", internal_service_secret=SecretStr(SECRET))
    return InternalApiClient(settings, httpx.AsyncClient(transport=handler, base_url="http://api"))


async def test_agent_config_and_retrieve() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/config"):
            return httpx.Response(
                200, json={"agent_version_id": str(VERSION), "system_prompt": "p"}
            )
        return httpx.Response(200, json={"items": [{"content": "c", "score": 0.5}]})

    api = client(httpx.MockTransport(handle))
    assert (await api.agent_config(ORG, VERSION))["system_prompt"] == "p"
    assert (await api.retrieve(ORG, VERSION, "price"))[0]["content"] == "c"
    token = seen[0].headers["Authorization"].removeprefix("Bearer ")
    assert jwt.decode(token, SECRET, algorithms=["HS256"], audience=AUDIENCE)["org"] == str(ORG)
    await api.aclose()


async def test_retrieve_fails_soft() -> None:
    api = client(httpx.MockTransport(lambda r: httpx.Response(503)))
    assert await api.retrieve(ORG, VERSION, "price") == []


async def test_voice_session_gets_its_own_long_timeout() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"call_id": "c"})

    api = client(httpx.MockTransport(handle))
    data = await api.open_voice_session("t", stream_id="s", provider_call_id="p")
    assert data == {"call_id": "c"}
    assert seen[0].extensions["timeout"]["read"] == 8.0  # not the 2 s of other api calls
    await api.aclose()


async def test_voice_session_retries_once_when_the_api_was_not_reached() -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={"call_id": "c"})

    api = client(httpx.MockTransport(handle))
    assert (await api.open_voice_session("t", stream_id=None, provider_call_id=None))["call_id"]
    assert calls == 2
    await api.aclose()


@pytest.mark.parametrize("failure", ["timeout", "409"])
async def test_voice_session_never_retries_a_request_the_api_may_have_handled(
    failure: str,
) -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if failure == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(409)

    api = client(httpx.MockTransport(handle))
    with pytest.raises(ApiClientError) as e:
        await api.open_voice_session("t", stream_id=None, provider_call_id=None)
    assert calls == 1
    assert e.value.status_code == (None if failure == "timeout" else 409)
    await api.aclose()
