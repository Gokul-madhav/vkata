"""The text test console: what the model is sent, which chunks it gets, and error handling."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.embeddings import FakeEmbeddings
from app.common.llm import ChatTurn, FakeChat, LLMError, RoutingChat
from app.common.storage import ObjectStorage
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.modules.knowledge.service import process_document
from app.tests.conftest import Factory
from app.tests.test_agents import READY

pytestmark = pytest.mark.usefixtures("clean")


async def setup_agent(
    client: httpx.AsyncClient, factory: Factory, **config: Any
) -> tuple[dict[str, str], uuid.UUID, str]:
    user = await factory.user()
    org = await factory.org(user)
    h = factory.headers(user, org)
    r = await client.post(
        "/api/v1/agents", json={"name": "Asha", "config": {**READY, **config}}, headers=h
    )
    return h, org, r.json()["id"]


def say(*texts: str) -> dict[str, Any]:
    roles = ["user", "assistant"]
    return {"messages": [{"role": roles[i % 2], "content": t} for i, t in enumerate(texts)]}


async def test_chat_sends_prompt_greeting_and_knowledge(
    client: httpx.AsyncClient,
    factory: Factory,
    chat: FakeChat,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
) -> None:
    h, org, agent = await setup_agent(client, factory)
    faq = await client.post(
        f"/api/v1/agents/{agent}/knowledge/faqs",
        json={"question": "What is the 2BHK price?", "answer": "A 2BHK starts at 80 lakh."},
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
    chat.replies.append("A 2BHK starts at eighty lakh. Would you like to visit?")

    r = await client.post(
        f"/api/v1/agents/{agent}/test/chat", json=say("What is the 2BHK price?"), headers=h
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reply"].startswith("A 2BHK starts")
    assert body["version_no"] is None and body["prompt_template_version"] == "agent-prompt/v4"
    assert body["retrieved"][0]["document_id"] == faq.json()["id"] and body["retrieved"][0]["used"]

    sent = chat.requests[-1]
    assert sent["model"] == "claude-haiku-5-5"
    assert "You are Asha" in str(sent["system"])
    turns: list[ChatTurn] = sent["turns"]  # type: ignore[assignment]
    assert [t.role for t in turns] == ["user", "assistant", "user"]
    assert turns[1].content == READY["greeting"]
    assert turns[-1].content.startswith("<knowledge>") and "80 lakh" in turns[-1].content
    assert turns[-1].content.endswith("What is the 2BHK price?")


async def test_chat_against_a_published_version(
    client: httpx.AsyncClient, factory: Factory, chat: FakeChat
) -> None:
    h, _, agent = await setup_agent(client, factory)
    v1 = (await client.post(f"/api/v1/agents/{agent}/publish", json={}, headers=h)).json()
    await client.patch(
        f"/api/v1/agents/{agent}", json={"config": {"greeting": "Changed greeting"}}, headers=h
    )

    r = await client.post(
        f"/api/v1/agents/{agent}/test/chat",
        json={"version_id": v1["id"], **say("hi", "Hello", "Tell me more")},
        headers=h,
    )
    assert r.json()["version_no"] == 1
    sent = chat.requests[-1]
    assert sent["system"] == v1["system_prompt"]
    turns: list[ChatTurn] = sent["turns"]  # type: ignore[assignment]
    assert turns[1].content == READY["greeting"]  # v1's greeting, not the edited draft's
    assert [t.content for t in turns[2:]] == ["hi", "Hello", "Tell me more"]


async def test_chat_errors(client: httpx.AsyncClient, factory: Factory, chat: FakeChat) -> None:
    h, _, agent = await setup_agent(client, factory)
    url = f"/api/v1/agents/{agent}/test/chat"
    assert (await client.post(url, json=say("hi", "hello"), headers=h)).status_code == 422
    assert (await client.post(url, json={"messages": []}, headers=h)).status_code == 422
    assert (
        await client.post(url, json={"version_id": str(uuid.uuid4()), **say("hi")}, headers=h)
    ).status_code == 404

    chat.error = LLMError("The model is rate limited. Try again shortly.", retryable=True)
    r = await client.post(url, json=say("hi"), headers=h)
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_error"
    chat.error = None

    # A business can't pick the model: what it sends is ignored.
    r = await client.patch(
        f"/api/v1/agents/{agent}",
        json={"config": {"providers": {"llm": {"provider": "openai", "model": "gpt-5.4-mini"}}}},
        headers=h,
    )
    assert r.status_code == 200
    assert r.json()["config"]["providers"]["llm"]["provider"] == "anthropic"
    assert (await client.post(url, json=say("hi"), headers=h)).status_code == 200
    assert chat.requests[-1]["model"] == "claude-haiku-5-5"


async def test_chat_is_rate_limited_per_user(
    client: httpx.AsyncClient, factory: Factory, app: Any, settings: ApiSettings
) -> None:
    app.state.settings = settings.model_copy(update={"rate_test_chat_user": "2/60"})
    h, _, agent = await setup_agent(client, factory)
    url = f"/api/v1/agents/{agent}/test/chat"
    codes = [(await client.post(url, json=say("hi"), headers=h)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_routing_chat_sends_gpt_models_to_openai() -> None:
    claude, gpt = FakeChat(replies=["from claude"]), FakeChat(replies=["from gpt"])
    chat = RoutingChat(claude, gpt)
    turns = [ChatTurn("user", "hi")]
    r1 = await chat.reply(model="gpt-5.4-mini", system="s", turns=turns, max_tokens=50)
    r2 = await chat.reply(model="claude-haiku-5-5", system="s", turns=turns, max_tokens=50)
    assert (r1.text, r2.text) == ("from gpt", "from claude")
    assert gpt.requests[0]["model"] == "gpt-5.4-mini"
