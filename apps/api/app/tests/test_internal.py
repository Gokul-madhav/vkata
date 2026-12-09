"""Internal API for the voice-engine: service-token auth, cached config, scoped retrieval."""

from __future__ import annotations

import time
import uuid
from typing import Any

import httpx
import jwt
import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api.internal import CACHE_PREFIX
from app.common.embeddings import FakeEmbeddings
from app.common.storage import ObjectStorage
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.modules.knowledge.service import process_document
from app.tests.conftest import Factory
from app.tests.test_agents import READY

pytestmark = pytest.mark.usefixtures("clean")


def token(settings: ApiSettings, org: uuid.UUID, **overrides: Any) -> str:
    now = int(time.time())
    claims = {
        "iss": "vkata-voice-engine",
        "aud": "vkata:internal",
        "sub": "voice-engine",
        "org": str(org),
        "iat": now,
        "exp": now + 60,
        **overrides,
    }
    secret = overrides.pop("secret", None) or settings.internal_service_secret.get_secret_value()
    claims.pop("secret", None)
    return jwt.encode(claims, secret, algorithm="HS256")


async def published(
    client: httpx.AsyncClient, factory: Factory
) -> tuple[uuid.UUID, dict[str, Any], dict[str, str]]:
    user = await factory.user()
    org = await factory.org(user)
    h = factory.headers(user, org)
    agent = (
        await client.post("/api/v1/agents", json={"name": "Asha", "config": READY}, headers=h)
    ).json()
    version = (
        await client.post(f"/api/v1/agents/{agent['id']}/publish", json={}, headers=h)
    ).json()
    return org, version, h


async def test_service_token_is_required_and_checked(
    client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    org, version, user_headers = await published(client, factory)
    url = f"/internal/v1/agent-versions/{version['id']}/config"
    bad = [
        {},
        user_headers,  # a user's access token is not a service token
        {"Authorization": f"Bearer {token(settings, org, aud='vkata:access')}"},
        {"Authorization": f"Bearer {token(settings, org, secret='x' * 40)}"},
        {"Authorization": f"Bearer {token(settings, org, exp=int(time.time()) + 3600)}"},
        {"Authorization": f"Bearer {token(settings, org, exp=int(time.time()) - 60)}"},
    ]
    for headers in bad:
        r = await client.get(url, headers=headers)
        assert r.status_code == 401, headers


async def test_config_is_served_and_cached(
    client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    org, version, _ = await published(client, factory)
    url = f"/internal/v1/agent-versions/{version['id']}/config"
    r = await client.get(url, headers={"Authorization": f"Bearer {token(settings, org)}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["system_prompt"] == version["system_prompt"]
    assert body["config"]["greeting"] == READY["greeting"]
    redis = Redis.from_url(settings.redis_url)
    assert await redis.exists(CACHE_PREFIX + version["id"])
    await redis.aclose()

    # Another org's token gets 404, from the cache path and from the database path alike.
    other = await factory.org(await factory.user())
    h_other = {"Authorization": f"Bearer {token(settings, other)}"}
    assert (await client.get(url, headers=h_other)).status_code == 404
    redis = Redis.from_url(settings.redis_url)
    await redis.flushdb()
    await redis.aclose()
    assert (await client.get(url, headers=h_other)).status_code == 404


async def test_retrieve_is_scoped_to_the_versions_agent(
    client: httpx.AsyncClient,
    factory: Factory,
    settings: ApiSettings,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
) -> None:
    org, version, h = await published(client, factory)
    faq = await client.post(
        f"/api/v1/agents/{version['agent_id']}/knowledge/faqs",
        json={"question": "When is the site office open?", "answer": "Every day from nine to six."},
        headers=h,
    )
    await process_document(
        create_sessionmaker(app_engine),
        storage,
        embedder,
        settings,
        organization_id=org,
        document_id=uuid.UUID(faq.json()["id"]),
    )
    url = f"/internal/v1/agent-versions/{version['id']}/retrieve"
    r = await client.post(
        url,
        json={"query": "site office open", "k": 3},
        headers={"Authorization": f"Bearer {token(settings, org)}"},
    )
    assert r.status_code == 200
    assert "nine to six" in r.json()["items"][0]["content"]

    other = await factory.org(await factory.user())
    r = await client.post(
        url,
        json={"query": "site office open"},
        headers={"Authorization": f"Bearer {token(settings, other)}"},
    )
    assert r.status_code == 404
