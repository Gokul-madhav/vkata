"""Agents: drafts, publishing, immutable versions, restore, roles and tenant isolation."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.members.roles import Role
from app.tests.conftest import Factory

pytestmark = pytest.mark.usefixtures("clean")

READY: dict[str, Any] = {
    "primary_objective": "Book a site visit.",
    "greeting": "Hello! This is Asha from Sunrise Homes.",
    "ai_disclosure_line": "This is an AI assistant.",
    "recording_disclosure_line": "This call is recorded.",
}


async def owner_ctx(factory: Factory) -> tuple[dict[str, str], uuid.UUID]:
    user = await factory.user()
    org = await factory.org(user)
    return factory.headers(user, org), org


async def create(client: httpx.AsyncClient, h: dict[str, str], **config: Any) -> dict[str, Any]:
    r = await client.post("/api/v1/agents", json={"name": "Asha", "config": config}, headers=h)
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


async def test_create_fills_defaults_and_lists(client: httpx.AsyncClient, factory: Factory) -> None:
    h, _ = await owner_ctx(factory)
    agent = await create(client, h, languages=["te-IN", "en-IN"])
    assert agent["status"] == "draft"
    assert agent["config"]["voices"] == {
        "te-IN": "kavitha_te_conversation",
        "en-IN": "simran_en_conversation",
    }
    assert agent["config"]["providers"]["llm"] == {
        "provider": "anthropic",
        "model": "claude-haiku-5-5",
    }
    assert not any("disclosure" in p for p in agent["publish_problems"])

    listed = (await client.get("/api/v1/agents", headers=h)).json()
    assert [a["id"] for a in listed["items"]] == [agent["id"]]
    assert listed["items"][0]["languages"] == ["te-IN", "en-IN"]


async def test_one_voice_can_speak_every_language(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    h, _ = await owner_ctx(factory)
    langs = ["en-IN", "hi-IN", "te-IN", "ta-IN", "kn-IN", "ml-IN"]
    voices = dict.fromkeys(langs, "pooja_te_conversation")
    agent = await create(client, h, languages=langs, voices=voices)
    assert agent["config"]["voices"] == voices


async def test_invalid_config_is_rejected(client: httpx.AsyncClient, factory: Factory) -> None:
    h, _ = await owner_ctx(factory)
    for bad in (
        {"languages": ["fr-FR"]},
        {"providers": {"llm": {"provider": "openai", "model": "gpt-x"}}},
        {"voices": {"en-IN": "someone_else"}},
        {"max_call_duration_s": 5},
        {"unknown_field": 1},
        {"handoff": {"enabled": True, "transfer_number": "98765"}},
    ):
        r = await client.post("/api/v1/agents", json={"name": "A", "config": bad}, headers=h)
        assert r.status_code == 422, bad
    agent = await create(client, h)
    r = await client.patch(
        f"/api/v1/agents/{agent['id']}", json={"config": {"languages": ["xx"]}}, headers=h
    )
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["loc"][:3] == ["body", "config", "languages"]


async def test_patch_merges_and_tracks_revisions(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    h, _ = await owner_ctx(factory)
    agent = await create(client, h, greeting="Hi")
    url = f"/api/v1/agents/{agent['id']}"
    r = await client.patch(
        url, json={"config": {"personality": "Calm"}, "expected_revision": 1}, headers=h
    )
    assert r.status_code == 200
    body = r.json()
    assert body["config"]["greeting"] == "Hi"  # untouched fields stay
    assert body["config"]["personality"] == "Calm"
    assert body["draft_revision"] == 2
    stale = await client.patch(url, json={"name": "B", "expected_revision": 1}, headers=h)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "draft_conflict"
    # Removing a language drops its voice; adding one picks the default.
    r = await client.patch(url, json={"config": {"languages": ["hi-IN"]}}, headers=h)
    assert r.json()["config"]["voices"] == {"hi-IN": "ritu_hi_conversation"}


async def test_publish_flow_and_version_history(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    h, _ = await owner_ctx(factory)
    agent = await create(client, h)
    url = f"/api/v1/agents/{agent['id']}"

    incomplete = await client.post(f"{url}/publish", json={}, headers=h)
    assert incomplete.status_code == 422
    assert incomplete.json()["error"]["code"] == "agent_incomplete"

    await client.patch(url, json={"config": READY}, headers=h)
    v1 = await client.post(f"{url}/publish", json={"note": "first"}, headers=h)
    assert v1.status_code == 201, v1.text
    assert v1.json()["version_no"] == 1
    assert "You are Asha" in v1.json()["system_prompt"]
    assert v1.json()["prompt_template_version"] == "agent-prompt/v8"

    again = await client.post(f"{url}/publish", json={}, headers=h)
    assert again.status_code == 409 and again.json()["error"]["code"] == "no_changes"

    await client.patch(url, json={"config": {"greeting": "Namaste!"}}, headers=h)
    got = (await client.get(url, headers=h)).json()
    assert got["status"] == "published" and got["has_unpublished_changes"] is True
    v2 = (await client.post(f"{url}/publish", json={}, headers=h)).json()
    assert v2["version_no"] == 2

    versions = (await client.get(f"{url}/versions", headers=h)).json()["items"]
    assert [v["version_no"] for v in versions] == [2, 1]
    old = (await client.get(f"{url}/versions/{v1.json()['id']}", headers=h)).json()
    assert old["config"]["greeting"] == READY["greeting"]  # the draft edit never reached v1

    restored = await client.post(f"{url}/versions/{v1.json()['id']}/restore", headers=h)
    assert restored.json()["config"]["greeting"] == READY["greeting"]
    assert restored.json()["has_unpublished_changes"] is True
    assert (await client.get(url, headers=h)).json()["current_version"]["version_no"] == 2


async def test_published_versions_are_immutable_in_the_database(
    client: httpx.AsyncClient, factory: Factory, engine: AsyncEngine, app_engine: AsyncEngine
) -> None:
    h, org = await owner_ctx(factory)
    agent = await create(client, h, **READY)
    version = (
        await client.post(f"/api/v1/agents/{agent['id']}/publish", json={}, headers=h)
    ).json()

    # The app role has no UPDATE/DELETE privilege on agent_versions...
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org)
        for sql in ("UPDATE agent_versions SET note = 'x'", "DELETE FROM agent_versions"):
            with pytest.raises(DBAPIError, match="permission denied"):
                await s.execute(text(sql))
            await s.rollback()
    # ...and even the owner role is stopped by the trigger.
    async with engine.connect() as conn:
        with pytest.raises(DBAPIError, match="immutable"):
            await conn.execute(
                text("UPDATE agent_versions SET system_prompt = 'evil' WHERE id = :id"),
                {"id": version["id"]},
            )


async def test_roles(client: httpx.AsyncClient, factory: Factory) -> None:
    owner = await factory.user()
    org = await factory.org(owner)
    agent = await create(client, factory.headers(owner, org), **READY)
    viewer, _ = await factory.user_in(org, Role.VIEWER)
    manager, _ = await factory.user_in(org, Role.MANAGER)
    hv, hm = factory.headers(viewer, org), factory.headers(manager, org)
    url = f"/api/v1/agents/{agent['id']}"

    assert (await client.get(url, headers=hv)).status_code == 200
    assert (await client.get("/api/v1/agents/catalog", headers=hv)).status_code == 200
    assert (await client.patch(url, json={"name": "X"}, headers=hv)).status_code == 403
    assert (await client.post(f"{url}/publish", json={}, headers=hv)).status_code == 403
    assert (await client.post(f"{url}/publish", json={}, headers=hm)).status_code == 201
    assert (await client.delete(url, headers=hm)).status_code == 403  # admin+
    assert (await client.delete(url, headers=factory.headers(owner, org))).status_code == 204
    assert (await client.get(url, headers=hv)).status_code == 404  # soft-deleted


async def test_other_orgs_agents_are_not_found(client: httpx.AsyncClient, factory: Factory) -> None:
    h_a, _ = await owner_ctx(factory)
    h_b, _ = await owner_ctx(factory)
    agent = await create(client, h_a, **READY)
    version = (
        await client.post(f"/api/v1/agents/{agent['id']}/publish", json={}, headers=h_a)
    ).json()
    url = f"/api/v1/agents/{agent['id']}"
    for method, path in (
        ("GET", url),
        ("PATCH", url),
        ("POST", f"{url}/publish"),
        ("GET", f"{url}/versions/{version['id']}"),
        ("GET", f"{url}/knowledge"),
        ("POST", f"{url}/test/chat"),
    ):
        body = {"messages": [{"role": "user", "content": "hi"}]} if "chat" in path else {}
        r = await client.request(method, path, json=body, headers=h_b)
        assert r.status_code == 404, (method, path, r.text)
    assert (await client.get("/api/v1/agents", headers=h_b)).json()["items"] == []
