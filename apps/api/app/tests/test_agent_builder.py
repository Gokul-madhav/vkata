"""Agent builder (brief -> questions -> whole agent) and the change-by-chat assistant."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest

from app.modules.agent_builder.llm import BuilderError, FakeBuilder
from app.modules.agent_builder.schemas import BuildIn
from app.modules.agent_builder.service import call_languages, config_from_build
from app.modules.agents.catalog import LANGUAGES
from app.modules.agents.config import AgentConfig
from app.modules.agents.prompt import build_system_prompt
from app.modules.members.roles import Role
from app.tests.conftest import Factory

pytestmark = pytest.mark.usefixtures("clean")

BRIEF = {
    "brief": "Call every Instagram enquiry, ask what project they need, stack, deadline, budget",
    "language": "te-IN",
    "natural_spoken": True,
    "mode": "bulk",
}

QUESTIONS = {
    "agent_name": "Kavya",
    "role": "IT Solutions Sales Agent",
    "business_placeholder": "e.g. Web, mobile and AI projects for small businesses",
    "next_step_options": ["Book a meeting", "Send details on WhatsApp", "Call back later"],
    "collect_options": ["Project type", "Technical stack", "Deadline", "Budget"],
    "objection": "too expensive",
    "objection_options": ["Explain value", "Suggest a smaller first phase", "Schedule callback"],
    "never_say_options": ["Never quote a final price", "Never promise a deadline"],
}

AGENT = {
    "name": "Kavya",
    "description": "Qualifies Instagram enquiries for IT projects and books a Google Meet.",
    "primary_objective": "Understand the project and book a Google Meet.",
    "personality": "Warm and curious.",
    "communication_style": "Short, friendly, code-mixed Telugu.",
    "business_info": "",
    "greeting": "హలో అండి, నేను Kavya, Digiclove నుండి. ఇప్పుడు మాట్లాడొచ్చా?",
    "call_flow": [
        {
            "label": "Reason for call",
            "instructions": "Say they enquired on Instagram. 'మీరు Instagram లో enquiry చేశారు కదా?'",
            "move_on_when": "they confirm",
        },
        {
            "label": "Qualify",
            "instructions": "Ask project type, stack, deadline, budget.",
            "move_on_when": "you have all four",
        },
        {
            "label": "Close",
            "instructions": "Confirm the meeting and thank them.",
            "move_on_when": "",
        },
        {"label": "", "instructions": "dropped: no label", "move_on_when": ""},
    ],
    "capture_fields": [
        {
            "label": "Project type",
            "hint": "web, app, AI",
            "kind": "text",
            "choices": [],
            "required": True,
        },
        {
            "label": "Budget",
            "hint": "in rupees",
            "kind": "number",
            "choices": [],
            "required": False,
        },
        {
            "label": "Interest level",
            "hint": "",
            "kind": "choice",
            "choices": ["High", "Medium", "Low"],
            "required": False,
        },
        {
            "label": "Budget",
            "hint": "duplicate label gets its own key",
            "kind": "choice",
            "choices": ["only one"],
            "required": False,
        },
    ],
    "conversation_rules": ["Never quote a final price."],
    "objection_handling": [{"objection": "too expensive", "response": "Explain the value."}],
    "closing_instructions": "Thank them and say the invite comes on WhatsApp.",
    "end_call_conditions": ["They are not interested."],
}


async def manager_headers(factory: Factory, role: Role = Role.OWNER) -> dict[str, str]:
    owner = await factory.user()
    org = await factory.org(owner)
    if role == Role.OWNER:
        return factory.headers(owner, org)
    user, _ = await factory.user_in(org, role)
    return factory.headers(user, org)


async def test_questions_are_tailored_and_clipped(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    builder.replies.append({**QUESTIONS, "collect_options": [f"Detail {n}" for n in range(12)]})
    r = await client.post("/api/v1/agent-builder/questions", json=BRIEF, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["agent_name"] == "Kavya" and body["objection"] == "too expensive"
    assert len(body["collect_options"]) == 8  # clipped
    sent = builder.requests[0]
    assert "Instagram" in sent["user"] and "Telugu" in sent["user"]
    assert sent["schema"]["additionalProperties"] is False


async def test_build_creates_a_draft_with_call_flow_and_capture_fields(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    builder.replies.append(AGENT)
    answers = {
        "next_step": "Book a meeting",
        "collect": ["Project type", "Budget"],
        "collect_more": "Possible to do a Google Meet",
        "objection": "too expensive",
        "objection_response": "Explain value",
        "never_say": ["Never quote a final price"],
    }
    r = await client.post(
        "/api/v1/agent-builder/build", json={**BRIEF, "answers": answers}, headers=h
    )
    assert r.status_code == 201, r.text
    agent = r.json()["agent"]
    cfg = agent["config"]
    assert agent["name"] == "Kavya" and agent["status"] == "draft"
    assert cfg["languages"] == ["te-IN", "en-IN"] and set(cfg["voices"]) == {"te-IN", "en-IN"}
    assert [s["label"] for s in cfg["call_flow"]] == ["Reason for call", "Qualify", "Close"]
    fields = {f["key"]: f for f in cfg["capture_fields"]}
    assert list(fields) == ["project_type", "budget", "interest_level", "budget_2"]
    assert fields["budget_2"]["kind"] == "text"  # a choice with one option became text
    assert fields["interest_level"]["choices"] == ["High", "Medium", "Low"]
    assert agent["publish_problems"] == []  # name, objective, greeting and voices are set
    user = builder.requests[0]["user"]
    assert "Never say or promise: Never quote a final price" in user
    assert "Possible to do a Google Meet" in user


async def test_hours_in_the_brief_become_the_booking_hours_once(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    brief = {**BRIEF, "brief": "Smile Care Dental, Kukatpally. Mon-Sat 10am to 8pm. Cleaning 800."}
    facts = {**AGENT, "business_info": "Open Monday to Saturday, 10 am to 8 pm."}
    builder.replies += [facts, facts, {**AGENT, "business_info": "Open daily 7am to 9pm."}]

    r = await client.post("/api/v1/agent-builder/build", json=brief, headers=h)
    assert r.status_code == 201, r.text
    taken = r.json()["calendar_hours"]
    assert taken[5] == {"open": True, "start": "10:00", "end": "20:00"} and not taken[6]["open"]
    assert r.json()["agent"]["hours_differ"] == []
    link = "/api/v1/calendar?from=2027-01-04&to=2027-01-04"
    assert (await client.get(link, headers=h)).json()["settings"]["hours"] == taken

    # The calendar has its own hours now: a second agent never changes them.
    r = await client.post("/api/v1/agent-builder/build", json=brief, headers=h)
    assert r.json()["calendar_hours"] is None and r.json()["agent"]["hours_differ"] == []
    r = await client.post("/api/v1/agent-builder/build", json=BRIEF, headers=h)
    assert r.json()["calendar_hours"] is None
    assert r.json()["agent"]["hours_differ"] == [
        {"days": [0, 1, 2, 3, 4, 5], "agent": "07:00-21:00", "calendar": "10:00-20:00"},
        {"days": [6], "agent": "07:00-21:00", "calendar": ""},
    ]


async def test_build_needs_a_manager_and_reports_model_errors(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    viewer = await manager_headers(factory, Role.VIEWER)
    r = await client.post("/api/v1/agent-builder/build", json=BRIEF, headers=viewer)
    assert r.status_code == 403
    h = await manager_headers(factory)
    builder.replies.append(BuilderError("The model is busy right now.", retryable=True))
    r = await client.post("/api/v1/agent-builder/build", json=BRIEF, headers=h)
    assert r.status_code == 503
    assert r.json()["error"]["message"] == "The model is busy right now."


async def _agent(client: httpx.AsyncClient, h: dict[str, str]) -> dict[str, Any]:
    r = await client.post(
        "/api/v1/agents",
        json={"name": "Asha", "config": {"greeting": "Hello!", "conversation_rules": ["Be kind"]}},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


async def test_assistant_proposes_changes_without_saving_them(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    agent = await _agent(client, h)
    builder.replies.append(
        {
            "reply": "Renamed her to Meera and added a rule about discounts.",
            "changes": [
                {"field": "name", "value_json": json.dumps("Meera")},
                {
                    "field": "conversation_rules",
                    "value_json": json.dumps(["Be kind", "Never offer discounts."]),
                },
                {"field": "greeting", "value_json": json.dumps("Hello!")},  # unchanged
            ],
        }
    )
    r = await client.post(
        f"/api/v1/agents/{agent['id']}/assistant",
        json={"message": "call her Meera and never offer discounts"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    p = r.json()["proposal"]
    assert p["changed"] == ["name", "conversation_rules"]
    assert p["name"] == "Meera"
    assert p["config"] == {"conversation_rules": ["Be kind", "Never offer discounts."]}
    assert p["before"]["conversation_rules"] == ["Be kind"] and p["before"]["name"] == "Asha"
    assert '"name": "Asha"' in builder.requests[0]["user"]
    # Nothing saved yet; applying is the normal draft update.
    current = (await client.get(f"/api/v1/agents/{agent['id']}", headers=h)).json()
    assert current["name"] == "Asha"
    r = await client.patch(
        f"/api/v1/agents/{agent['id']}",
        json={"name": p["name"], "config": p["config"], "expected_revision": p["base_revision"]},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["name"] == "Meera"


async def test_assistant_retries_an_invalid_change_once(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    agent = await _agent(client, h)
    builder.replies += [
        {"reply": "Done.", "changes": [{"field": "speaking_speed", "value_json": "9"}]},
        {
            "reply": "Set to the fastest allowed.",
            "changes": [{"field": "speaking_speed", "value_json": "2.0"}],
        },
    ]
    r = await client.post(
        f"/api/v1/agents/{agent['id']}/assistant", json={"message": "talk much faster"}, headers=h
    )
    assert r.status_code == 200, r.text
    assert r.json()["proposal"]["config"] == {"speaking_speed": 2.0}
    assert "rejected" in builder.requests[1]["user"]


async def test_assistant_answer_without_changes_and_other_org(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    agent = await _agent(client, h)
    builder.replies.append({"reply": "She greets with 'Hello!'.", "changes": []})
    r = await client.post(
        f"/api/v1/agents/{agent['id']}/assistant",
        json={"message": "how does she greet?"},
        headers=h,
    )
    assert r.json() == {"reply": "She greets with 'Hello!'.", "proposal": None}
    other = await manager_headers(factory)
    r = await client.post(
        f"/api/v1/agents/{agent['id']}/assistant", json={"message": "hi"}, headers=other
    )
    assert r.status_code == 404
    r = await client.post(
        f"/api/v1/agents/{uuid.uuid4()}/assistant", json={"message": "hi"}, headers=h
    )
    assert r.status_code == 404


def test_call_flow_and_capture_fields_reach_the_prompt() -> None:
    config = AgentConfig.model_validate(
        {
            "call_flow": [
                {"label": "Qualify", "instructions": "Ask the budget.", "move_on_when": "known"}
            ],
            "capture_fields": [
                {"key": "budget", "label": "Budget", "kind": "number", "required": True},
                {
                    "key": "interest",
                    "label": "Interest",
                    "kind": "choice",
                    "choices": ["High", "Low"],
                },
            ],
        }
    )
    prompt = build_system_prompt("Kavya", config)
    assert "## How the call goes" in prompt
    assert "1. Qualify: Ask the budget. (Move on when: known)" in prompt
    assert "- Budget (important): a number" in prompt
    assert "- Interest: one of: High, Low" in prompt
    with pytest.raises(ValueError):
        AgentConfig.model_validate(
            {"capture_fields": [{"key": "a", "label": "A"}, {"key": "a", "label": "B"}]}
        )


def test_build_steps_carry_their_example_line_and_faqs_join_the_facts() -> None:
    data = {
        "name": "Kavya",
        "business_info": "We build web, mobile and AI apps.",
        "faqs": [
            {"question": "Do you do mobile apps?", "answer": "Yes, Android and iOS."},
            {"question": "", "answer": "dropped"},
        ],
        "call_flow": [
            {
                "label": "Qualify project",
                "instructions": "Ask the project type first, then the stack.",
                "example_line": "ఏ టైప్ ప్రాజెక్ట్ ప్లాన్ చేస్తున్నారు అండి?",
                "move_on_when": "once you know the type and stack",
            }
        ],
    }
    body = BuildIn.model_validate({**BRIEF, "answers": {}})
    _, config = config_from_build(data, body)
    step = config["call_flow"][0]
    assert step["instructions"] == (
        "Ask the project type first, then the stack. For example: 'ఏ టైప్ ప్రాజెక్ట్ ప్లాన్ చేస్తున్నారు అండి?'"
    )
    assert config["business_info"] == (
        "We build web, mobile and AI apps.\n\nCommon questions:\n"
        "Q: Do you do mobile apps? A: Yes, Android and iOS."
    )


async def test_assistant_can_add_every_language(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    h = await manager_headers(factory)
    agent = await _agent(client, h)
    every = [agent["config"]["languages"][0]]
    every += [code for code in LANGUAGES if code not in every]
    builder.replies.append(
        {
            "reply": "She now speaks all six languages.",
            "changes": [{"field": "languages", "value_json": json.dumps(every)}],
        }
    )
    r = await client.post(
        f"/api/v1/agents/{agent['id']}/assistant", json={"message": "add every language"}, headers=h
    )
    assert r.status_code == 200, r.text
    system = builder.requests[0]["system"]
    assert "1-3" not in system.split("- languages: ")[1].splitlines()[0]
    assert all(f'"{code}"' in system for code in LANGUAGES)
    p = r.json()["proposal"]
    assert p["config"]["languages"] == every
    r = await client.patch(
        f"/api/v1/agents/{agent['id']}",
        json={"config": p["config"], "expected_revision": p["base_revision"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["config"]["languages"] == every
    assert set(r.json()["config"]["voices"]) == set(every)


@pytest.mark.parametrize(
    ("brief", "picked", "want"),
    [
        ("Call parents about admissions", "en-IN", ["en-IN"]),
        ("Call parents and speak Telugu", "en-IN", ["te-IN", "en-IN"]),
        ("Speak in Telugu, Hindi and English", "en-IN", ["te-IN", "hi-IN", "en-IN"]),
        ("English first, Tamil if they prefer", "en-IN", ["en-IN", "ta-IN"]),
        ("Also speak Telugu when asked", "hi-IN", ["hi-IN", "te-IN", "en-IN"]),
        ("తెలుగులో మాట్లాడాలి", "en-IN", ["te-IN", "en-IN"]),
        ("ग्राहकों से हिंदी में बात करे", "en-IN", ["hi-IN", "en-IN"]),
        ("We are an English medium school in Tamil Nadu", "en-IN", ["en-IN"]),
        ("Hindi classes for children. Do not speak Hindi, talk in Kannada", "en-IN",
         ["kn-IN", "en-IN"]),
    ],
)  # fmt: skip
def test_languages_named_in_the_brief(brief: str, picked: str, want: list[str]) -> None:
    body = BuildIn.model_validate({"brief": brief, "language": picked})
    assert call_languages(body) == want
    assert config_from_build(AGENT, body)[1]["languages"] == want


async def test_a_full_plan_is_told_before_any_paid_question(
    client: httpx.AsyncClient, factory: Factory, builder: FakeBuilder
) -> None:
    owner = await factory.user()
    h = factory.headers(owner, await factory.org(owner, plan="trial"))  # one agent
    r = await client.post("/api/v1/agents", json={"name": "Asha"}, headers=h)
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/agent-builder/questions", json=BRIEF, headers=h)
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_limit_agents"
    assert builder.requests == []
