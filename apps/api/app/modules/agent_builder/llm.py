"""The builder's model call: Claude with structured outputs (`output_config.format`, a JSON
schema), so the reply is always JSON in the requested shape; the service validates it again.

Model: AGENT_BUILDER_MODEL, else ANALYSIS_MODEL. Thinking stays adaptive (the model default)
with `effort` from settings. Server-side refusal fallbacks are on for the models that take them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

import anthropic

from app.core.settings import ApiSettings
from app.modules.calls.costs import UsageItem

FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"})


class BuilderError(Exception):
    """The model call failed. The message is safe to show (no secrets, no prompt text)."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class BuilderReply:
    data: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int


class BuilderModel(Protocol):
    async def generate(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> BuilderReply: ...


class MeteredBuilder:
    """Counts what the calls through it used, so they can be charged."""

    def __init__(self, inner: BuilderModel) -> None:
        self._inner = inner
        self.usage: list[UsageItem] = []

    async def generate(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> BuilderReply:
        r = await self._inner.generate(
            system=system, user=user, schema=schema, max_tokens=max_tokens
        )
        self.usage = add_usage(self.usage, r.model, r.input_tokens, r.output_tokens)
        return r


def add_usage(
    items: list[UsageItem], model: str, input_tokens: int, output_tokens: int, cached: int = 0
) -> list[UsageItem]:
    """`items` plus one model answer's tokens (one item per metric, as call_cost wants)."""
    total = {i.metric: i.quantity for i in items}
    for metric, n in (
        ("llm_input_tokens", input_tokens),
        ("llm_output_tokens", output_tokens),
        ("llm_cache_read_tokens", cached),
    ):
        total[metric] = total.get(metric, Decimal(0)) + n
    return [UsageItem(m, n, f"anthropic:{model}") for m, n in total.items()]


def builder_model_name(settings: ApiSettings) -> str:
    return settings.agent_builder_model or settings.analysis_model


class AnthropicBuilder:
    def __init__(self, settings: ApiSettings) -> None:
        key = settings.anthropic_api_key.get_secret_value()
        self._model = builder_model_name(settings)
        self._effort = settings.agent_builder_effort
        self._fallbacks = settings.agent_builder_fallbacks
        self._client = (
            anthropic.AsyncAnthropic(
                api_key=key, timeout=settings.agent_builder_timeout_s, max_retries=1
            )
            if key
            else None
        )

    async def generate(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> BuilderReply:
        if self._client is None:
            raise BuilderError("ANTHROPIC_API_KEY is not set, so the agent builder can't run")
        extra: dict[str, Any] = {}
        if self._fallbacks and self._model in FALLBACK_MODELS:
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        create: Any = self._client.beta.messages.create
        try:
            msg = await create(
                model=self._model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "effort": self._effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                **extra,
            )
        except anthropic.RateLimitError as e:
            blocked = "of 0 " in str(e.message)
            why = (
                f"Your Anthropic workspace allows 0 requests per minute for {self._model}: "
                "set AGENT_BUILDER_MODEL to a model you can use."
                if blocked
                else "The model is busy right now. Try again in a minute."
            )
            raise BuilderError(why, retryable=not blocked) from e
        except anthropic.AuthenticationError as e:
            raise BuilderError("The Anthropic API key was rejected.") from e
        except anthropic.APITimeoutError as e:
            raise BuilderError("The model took too long. Try again.", retryable=True) from e
        except anthropic.APIConnectionError as e:
            raise BuilderError("Couldn't reach the model provider.", retryable=True) from e
        except anthropic.APIStatusError as e:
            raise BuilderError(
                f"The model provider returned HTTP {e.status_code}.",
                retryable=e.status_code >= 500,
            ) from e
        if msg.stop_reason == "refusal":
            raise BuilderError("The model declined this request. Try describing it differently.")
        if msg.stop_reason == "max_tokens":
            raise BuilderError("The answer was cut off. Try a shorter request.", retryable=True)
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        try:
            data = json.loads(text)
        except ValueError as e:
            raise BuilderError("The model did not return JSON.", retryable=True) from e
        if not isinstance(data, dict):
            raise BuilderError("The model returned an unexpected answer.", retryable=True)
        return BuilderReply(
            data=data,
            model=msg.model,
            input_tokens=msg.usage.input_tokens + (msg.usage.cache_read_input_tokens or 0),
            output_tokens=msg.usage.output_tokens,
        )


@dataclass
class FakeBuilder:
    """Tests: answers from a script (dicts, or a BuilderError to raise)."""

    replies: list[dict[str, Any] | BuilderError] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)

    async def generate(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> BuilderReply:
        self.requests.append({"system": system, "user": user, "schema": schema})
        if not self.replies:
            raise BuilderError("no scripted reply")
        reply = self.replies.pop(0)
        if isinstance(reply, BuilderError):
            raise reply
        return BuilderReply(reply, "fake-builder", 100, 50)
