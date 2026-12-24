"""The analysis model call. Claude with structured outputs (`output_config.format`, a JSON
schema): the reply is guaranteed to be JSON in that shape, then validated again in Pydantic.

Models: the org's `analysis_model` setting, else ANALYSIS_MODEL (default Claude Opus 5.5).
Thinking stays at the model default (adaptive) with `effort` from settings. For models that
support it, server-side refusal fallbacks are on (beta `server-side-fallback-2026-07-01`,
`fallbacks: "default"`), so a policy decline is retried on a fallback model in the same call.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from app.core.settings import ApiSettings
from app.modules.analysis.schema import OUTPUT_SCHEMA

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models whose request accepts `fallbacks: "default"` (claude-api skill, 2026-11).
FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"})
ANALYSIS_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")


class AnalysisError(Exception):
    """The model call failed. `retryable`: try again later (rate limit, outage)."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class RawAnalysis:
    data: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int


class Analyzer(Protocol):
    async def analyse(
        self, *, model: str, system: str, user: str, correction: str | None = None
    ) -> RawAnalysis: ...

    async def aclose(self) -> None: ...


class AnthropicAnalyzer:
    def __init__(self, settings: ApiSettings) -> None:
        key = settings.anthropic_api_key.get_secret_value()
        self._effort = settings.analysis_effort
        self._fallbacks = settings.analysis_fallbacks
        self._client = (
            anthropic.AsyncAnthropic(
                api_key=key, timeout=settings.analysis_timeout_s, max_retries=2
            )
            if key
            else None
        )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.close()

    async def analyse(
        self, *, model: str, system: str, user: str, correction: str | None = None
    ) -> RawAnalysis:
        if self._client is None:
            raise AnalysisError("ANTHROPIC_API_KEY is not set, so calls can't be analysed")
        messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        if correction:
            messages = [{"role": "user", "content": f"{user}\n\n{correction}"}]
        extra: dict[str, Any] = {}
        if self._fallbacks and model in FALLBACK_MODELS:
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        # Built as a dict: `effort` and `model` come from settings as plain strings.
        create: Any = self._client.beta.messages.create
        try:
            msg = await create(
                model=model,
                max_tokens=16000,
                system=system,
                messages=messages,
                output_config={
                    "effort": self._effort,
                    "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
                },
                **extra,
            )
        except anthropic.RateLimitError as e:
            # A workspace limit of 0 for this model never clears: say so, don't retry.
            blocked = "of 0 " in str(e.message)
            why = (
                f"Your Anthropic workspace allows 0 requests per minute for {model}: "
                "choose another analysis model or raise the limit."
                if blocked
                else "The analysis model is rate limited."
            )
            raise AnalysisError(why, retryable=not blocked) from e
        except anthropic.AuthenticationError as e:
            raise AnalysisError("The Anthropic API key was rejected.") from e
        except anthropic.APITimeoutError as e:
            raise AnalysisError("The analysis model took too long.", retryable=True) from e
        except anthropic.APIConnectionError as e:
            raise AnalysisError("Couldn't reach the model provider.", retryable=True) from e
        except anthropic.APIStatusError as e:
            empty = "credit balance" in str(e.message).lower()
            raise AnalysisError(
                "The Anthropic credit balance is too low."
                if empty
                else f"The model provider returned HTTP {e.status_code}.",
                retryable=e.status_code >= 500,
            ) from e
        if msg.stop_reason == "refusal":
            raise AnalysisError("The model declined to analyse this call.")
        if msg.stop_reason == "max_tokens":
            raise AnalysisError("The analysis was cut off (max tokens).", retryable=True)
        text = "".join(b.text for b in msg.content if b.type == "text").strip()
        try:
            data = json.loads(text)
        except ValueError as e:
            raise AnalysisError("The model did not return JSON.", retryable=True) from e
        if not isinstance(data, dict):
            raise AnalysisError("The model returned JSON that is not an object.", retryable=True)
        return RawAnalysis(
            data=data,
            model=msg.model,
            input_tokens=msg.usage.input_tokens + (msg.usage.cache_read_input_tokens or 0),
            output_tokens=msg.usage.output_tokens,
        )


@dataclass
class FakeAnalyzer:
    """Tests: answers from a script (dicts, or an AnalysisError to raise)."""

    replies: list[dict[str, Any] | AnalysisError] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)

    async def aclose(self) -> None:
        return None

    async def analyse(
        self, *, model: str, system: str, user: str, correction: str | None = None
    ) -> RawAnalysis:
        self.requests.append({"model": model, "user": user, "correction": correction})
        reply = self.replies.pop(0)
        if isinstance(reply, AnalysisError):
            raise reply
        return RawAnalysis(data=reply, model=model, input_tokens=1200, output_tokens=300)


def create_analyzer(settings: ApiSettings) -> Analyzer:
    return AnthropicAnalyzer(settings)
