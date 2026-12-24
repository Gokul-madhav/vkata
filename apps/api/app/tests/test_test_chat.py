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
from app.modules.agents.search_words import english_search_words, needed
from app.modules.billing import service as billing
from app.modules.calls.costs import UsageItem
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
    assert body["version_no"] is None and body["prompt_template_version"] == "agent-prompt/v9"
    assert body["retrieved"][0]["document_id"] == faq.json()["id"] and body["retrieved"][0]["used"]

    sent = chat.requests[-1]
    assert sent["model"] == "claude-haiku-5-5"
    assert "You are Asha" in str(sent["system"])
    assert "Free times to book, from the business's live calendar" in str(sent["system"])
    turns: list[ChatTurn] = sent["turns"]  # type: ignore[assignment]
    assert [t.role for t in turns] == ["user", "assistant", "user"]
    assert turns[1].content == READY["greeting"]
    assert turns[-1].content.startswith("<knowledge>") and "80 lakh" in turns[-1].content
    assert "\nWhat is the 2BHK price?\n(Reply in English. " in turns[-1].content


async def test_a_question_in_telugu_is_searched_with_english_words(
    client: httpx.AsyncClient,
    factory: Factory,
    chat: FakeChat,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    charged: list[list[UsageItem]] = []
    charge = billing.charge_usage

    async def spy(*args: Any, **kwargs: Any) -> Any:
        charged.append(args[3])
        return await charge(*args, **kwargs)

    monkeypatch.setattr(billing, "charge_usage", spy)
    h, org, agent = await setup_agent(client, factory, languages=["te-IN", "en-IN"])
    url = f"/api/v1/agents/{agent}/test/chat"
    # No documents: no extra model call.
    await client.post(url, json=say("cleaning entha avutundi"), headers=h)
    assert len(chat.requests) == 1 and len(charged[-1]) == 3

    faq = await client.post(
        f"/api/v1/agents/{agent}/knowledge/faqs",
        json={"question": "Teeth cleaning price?", "answer": "It costs 800 rupees."},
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
    chat.requests.clear()
    chat.replies += ["teeth cleaning price", "Eight hundred rupees."]
    r = (await client.post(url, json=say("ఇది ఎంత అవుతుంది?"), headers=h)).json()
    assert r["reply"] == "Eight hundred rupees." and r["retrieved"][0]["used"]
    words, reply = chat.requests
    assert words["model"] == "claude-haiku-5-5"
    asked: list[ChatTurn] = words["turns"]  # type: ignore[assignment]
    assert asked == [ChatTurn("user", "Caller: ఇది ఎంత అవుతుంది?")]
    turns: list[ChatTurn] = reply["turns"]  # type: ignore[assignment]
    assert "800 rupees" in turns[-1].content
    assert "with an offer on exactly that if there is one; leave the rest out" in turns[-1].content
    assert [i.quantity for i in charged[-1] if i.metric == "llm_input_tokens"] == [100, 100]

    # Nothing asked: the word NONE is not searched. A failed call: the message alone is.
    chat.replies += ["NONE", "You're welcome."]
    r = (await client.post(url, json=say("థాంక్యూ"), headers=h)).json()
    assert r["reply"] == "You're welcome." and not r["retrieved"][0]["used"]
    chat.error = LLMError("down")
    assert await english_search_words(chat, asked) == ("", None)


def test_only_other_languages_need_english_search_words() -> None:
    assert needed("ధర ఎంత?", ["en-IN"]) and needed("price entha", ["en-IN", "te-IN"])
    assert not needed("What is the price? ₹500 café", ["en-IN"])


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
    assert str(sent["system"]).startswith(v1["system_prompt"])
    turns: list[ChatTurn] = sent["turns"]  # type: ignore[assignment]
    assert turns[1].content == READY["greeting"]  # v1's greeting, not the edited draft's
    assert [t.content.split("\n")[0] for t in turns[2:]] == ["hi", "Hello", "Tell me more"]


async def test_every_caller_message_says_which_language_to_answer_in(
    client: httpx.AsyncClient, factory: Factory, chat: FakeChat
) -> None:
    h, _, agent = await setup_agent(client, factory)
    url = f"/api/v1/agents/{agent}"
    await client.patch(url, json={"config": {"languages": ["te-IN", "en-IN", "hi-IN"]}}, headers=h)
    said = ("హా చెప్పండి", "...", "Who gave you my number?", "...", "okay")
    r = await client.post(f"{url}/test/chat", json=say(*said), headers=h)
    assert r.status_code == 200, r.text
    turns: list[ChatTurn] = chat.requests[-1]["turns"]  # type: ignore[assignment]
    assert turns[0].content == "(The call has connected.)"
    # The rest of the note is about style and the question the agent just asked.
    assert [t.content.split(".")[0] for t in turns if t.role == "user"][1:] == [
        "హా చెప్పండి\n(Reply in Telugu",
        "Who gave you my number?\n(Reply in English",
        "okay\n(Reply in English",
    ]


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


async def test_the_language_comes_from_the_caller_not_from_the_knowledge(
    client: httpx.AsyncClient,
    factory: Factory,
    chat: FakeChat,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
) -> None:
    h, org, agent = await setup_agent(client, factory, languages=["te-IN", "hi-IN", "en-IN"])
    faq = await client.post(
        f"/api/v1/agents/{agent}/knowledge/faqs",
        json={
            "question": "What is the 2BHK price?",
            "answer": "यह फ्लैट अस्सी लाख का है। आपको क्या चाहिए?",
        },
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
    url = f"/api/v1/agents/{agent}/test/chat"
    chat.replies += ["2BHK price", "Eighty lakh."]
    r = await client.post(url, json=say("What is the 2BHK price?"), headers=h)
    assert r.status_code == 200 and r.json()["retrieved"][0]["used"]
    turns: list[ChatTurn] = chat.requests[-1]["turns"]  # type: ignore[assignment]
    last = turns[-1].content
    assert "अस्सी" in last and "(Reply in English." in last and "Reply in Hindi" not in last


async def test_a_draft_without_a_language_does_not_crash(
    client: httpx.AsyncClient, factory: Factory, chat: FakeChat
) -> None:
    h, _, agent = await setup_agent(client, factory, languages=[], voices={})
    url = f"/api/v1/agents/{agent}"
    assert (await client.get(f"{url}/prompt", headers=h)).status_code == 200
    chat.replies.append("Hello!")
    r = await client.post(f"{url}/test/chat", json=say("Hi"), headers=h)
    assert r.status_code == 200, r.text
    r = await client.post(f"{url}/test/voice-session", json={}, headers=h)
    assert r.status_code == 422 and "language" in r.json()["error"]["message"]
