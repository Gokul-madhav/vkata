"""The in-app assistant's model call: Claude with tools (Messages API, manual loop in the api).

One `turn` is one model request. The router runs the loop: tool calls run here in the api with
the signed-in user's own tenant and role, results go back, until the model answers in text.
Model: AGENT_BUILDER_MODEL, else ANALYSIS_MODEL; effort ASSISTANT_EFFORT (chat: low).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from app.core.settings import ApiSettings
from app.modules.agent_builder.llm import FALLBACK_BETA, FALLBACK_MODELS, builder_model_name


class AssistantError(Exception):
    """The model call failed. The message is safe to show."""


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class AssistantTurn:
    content: list[Any]  # passed back unchanged as the assistant message (thinking blocks too)
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0


class AssistantModel(Protocol):
    async def turn(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantTurn: ...


class AnthropicAssistant:
    def __init__(self, settings: ApiSettings) -> None:
        key = settings.anthropic_api_key.get_secret_value()
        self._model = builder_model_name(settings)
        self._effort = settings.assistant_effort
        self._fallbacks = settings.agent_builder_fallbacks
        self._client = (
            anthropic.AsyncAnthropic(api_key=key, timeout=90.0, max_retries=1) if key else None
        )

    async def turn(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantTurn:
        if self._client is None:
            raise AssistantError("ANTHROPIC_API_KEY is not set, so the assistant can't answer.")
        extra: dict[str, Any] = {}
        if self._fallbacks and self._model in FALLBACK_MODELS:
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        create: Any = self._client.beta.messages.create
        try:
            msg = await create(
                model=self._model,
                max_tokens=4000,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                tools=tools,
                output_config={"effort": self._effort},
                **extra,
            )
        except anthropic.RateLimitError as e:
            raise AssistantError("The assistant is busy right now. Try again in a minute.") from e
        except anthropic.AuthenticationError as e:
            raise AssistantError("The Anthropic API key was rejected.") from e
        except anthropic.APITimeoutError as e:
            raise AssistantError("The assistant took too long. Try again.") from e
        except anthropic.APIConnectionError as e:
            raise AssistantError("Couldn't reach the model provider.") from e
        except anthropic.APIStatusError as e:
            raise AssistantError(f"The model provider returned HTTP {e.status_code}.") from e
        if msg.stop_reason == "refusal":
            raise AssistantError("The assistant can't help with that. Try asking differently.")
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        calls = [
            ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else {})
            for b in msg.content
            if b.type == "tool_use"
        ]
        return AssistantTurn(
            list(msg.content),
            text,
            calls,
            str(msg.stop_reason),
            model=msg.model,
            input_tokens=msg.usage.input_tokens + (msg.usage.cache_creation_input_tokens or 0),
            output_tokens=msg.usage.output_tokens,
            cached_tokens=msg.usage.cache_read_input_tokens or 0,
        )


@dataclass
class FakeAssistant:
    """Tests: each scripted turn is a text answer or a list of (tool name, input) calls."""

    turns: list[str | list[tuple[str, dict[str, Any]]] | AssistantError] = field(
        default_factory=list
    )
    requests: list[dict[str, Any]] = field(default_factory=list)

    async def turn(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantTurn:
        self.requests.append({"system": system, "messages": list(messages), "tools": tools})
        if not self.turns:
            raise AssistantError("no scripted turn")
        t = self.turns.pop(0)
        if isinstance(t, AssistantError):
            raise t
        if isinstance(t, str):
            return AssistantTurn([{"type": "text", "text": t}], t, [], "end_turn")
        calls = [ToolCall(f"tu_{i}", n, inp) for i, (n, inp) in enumerate(t)]
        content = [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls
        ]
        return AssistantTurn(content, "", calls, "tool_use")
