from __future__ import annotations

import uuid

import httpx
import jwt
from pydantic import SecretStr

from voice_engine.api_client import AUDIENCE, ISSUER, InternalApiClient, service_token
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
