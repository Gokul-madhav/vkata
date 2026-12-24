"""The in-app assistant: tools run under the caller's own org, changes only become buttons."""

from __future__ import annotations

import httpx

from app.modules.assistant.llm import AssistantError, FakeAssistant
from app.tests.conftest import Factory
from app.tests.phase4 import API, campaign, ready_org


def ask(text: str, page: str = "/") -> dict[str, object]:
    return {"messages": [{"role": "user", "content": text}], "page": page}


async def test_answers_with_tools_and_navigates(
    client: httpx.AsyncClient, factory: Factory, assistant: FakeAssistant
) -> None:
    org = await ready_org(client, factory)
    assistant.turns += [
        [("list_agents", {}), ("get_overview", {})],
        [("navigate", {"page": "agent", "agent_id": str(org.agent_id), "tab": "instant"})],
        "Here is your agent's Instant leads tab.",
    ]
    r = await client.post(f"{API}/assistant/chat", json=ask("open my agent's leads"), headers=org.h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reply"] == "Here is your agent's Instant leads tab."
    assert body["actions"] == [
        {
            "type": "navigate",
            "label": body["actions"][0]["label"],
            "to": f"/agents/{org.agent_id}?tab=instant",
            "action": None,
            "id": None,
        }
    ]
    # The tool results went back to the model in one user message, with real data.
    second = assistant.requests[1]["messages"]
    results = [x for x in second[-1]["content"] if x["type"] == "tool_result"]
    assert [x["type"] for x in results] == ["tool_result", "tool_result"]
    assert str(org.agent_id) in results[0]["content"]
    assert "credits_left_this_month" in results[1]["content"]
    assert "on the page '/'" in assistant.requests[0]["system"]


async def test_changes_are_only_offered_and_other_orgs_are_hidden(
    client: httpx.AsyncClient, factory: Factory, assistant: FakeAssistant
) -> None:
    org = await ready_org(client, factory)
    other = await ready_org(client, factory)
    assistant.turns += [
        [
            ("suggest_action", {"action": "publish_agent", "agent_id": str(org.agent_id)}),
            ("get_agent", {"agent_id": str(other.agent_id)}),  # someone else's agent
            ("navigate", {"page": "agent", "agent_id": "not-an-id"}),
            ("drop_tables", {}),
        ],
        "Click the button to publish.",
    ]
    r = await client.post(f"{API}/assistant/chat", json=ask("publish it"), headers=org.h)
    assert r.status_code == 200, r.text
    assert [(a["type"], a["action"], a["id"]) for a in r.json()["actions"]] == [
        ("confirm", "publish_agent", str(org.agent_id))
    ]
    results = [
        x for x in assistant.requests[1]["messages"][-1]["content"] if x["type"] == "tool_result"
    ]
    assert [x.get("is_error", False) for x in results] == [False, True, True, True]
    assert "No such agent" in results[1]["content"]
    assert all(str(other.agent_id) not in str(x["content"]) for x in results)


async def test_deleted_campaigns_are_not_offered(
    client: httpx.AsyncClient, factory: Factory, assistant: FakeAssistant
) -> None:
    org = await ready_org(client, factory)
    gone = await campaign(client, org, name="Old offer")
    r = await client.delete(f"{API}/campaigns/{gone['id']}", headers=org.h)
    assert r.status_code == 204
    assistant.turns += [
        [("list_campaigns", {}), ("navigate", {"page": "campaign", "campaign_id": gone["id"]})],
        "There are no campaigns.",
    ]
    r = await client.post(f"{API}/assistant/chat", json=ask("my campaigns?"), headers=org.h)
    assert r.status_code == 200 and r.json()["actions"] == []
    assert "Old offer" not in str(assistant.requests[1]["messages"][-1])


async def test_bad_input_and_model_errors(
    client: httpx.AsyncClient, factory: Factory, assistant: FakeAssistant
) -> None:
    org = await ready_org(client, factory)
    r = await client.post(
        f"{API}/assistant/chat",
        json={"messages": [{"role": "assistant", "content": "hi"}]},
        headers=org.h,
    )
    assert r.status_code == 422
    r = await client.post(f"{API}/assistant/chat", json=ask("x" * 5000), headers=org.h)
    assert r.status_code == 422
    assistant.turns.append(AssistantError("The assistant is busy right now."))
    r = await client.post(f"{API}/assistant/chat", json=ask("hello"), headers=org.h)
    assert r.status_code == 502 and "busy" in r.text
    r = await client.post(f"{API}/assistant/chat", json=ask("hello"))
    assert r.status_code == 401
