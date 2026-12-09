"""Conversation LLM interface for the agent test console (the live call path is in the
voice-engine, Phase 6). Claude via the official `anthropic` SDK (2.x), GPT models via the
official `openai` SDK; a scripted fake for tests.

Request shape follows ADR 0001's realtime settings for Claude Haiku 5.5: thinking disabled,
effort low, short replies, automatic prompt caching (the system prompt is the stable prefix).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

import anthropic
import openai
from anthropic.types import AssistantMessageParam, MessageParam, UserMessageParam

from app.core.settings import ApiSettings


class LLMError(Exception):
    """The model call failed. The message is safe to show (no secrets, no prompt text)."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class ChatTurn:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class ChatReply:
    text: str
    model: str
    stop_reason: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0


class ChatModel(Protocol):
    async def reply(
        self, *, model: str, system: str, turns: Sequence[ChatTurn], max_tokens: int
    ) -> ChatReply: ...


class AnthropicChat:
    def __init__(self, api_key: str, *, timeout_s: float) -> None:
        self._api_key = api_key
        self._client = (
            anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout_s, max_retries=1)
            if api_key
            else None
        )

    async def reply(
        self, *, model: str, system: str, turns: Sequence[ChatTurn], max_tokens: int
    ) -> ChatReply:
        if self._client is None:
            raise LLMError("ANTHROPIC_API_KEY is not set, so the test console can't call Claude")
        messages: list[MessageParam] = [
            UserMessageParam(role="user", content=t.content)
            if t.role == "user"
            else AssistantMessageParam(role="assistant", content=t.content)
            for t in turns
        ]
        try:
            msg = await self._client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                thinking={"type": "disabled"},
                output_config={"effort": "low"},
                cache_control={"type": "ephemeral"},
            )
        except anthropic.RateLimitError as e:
            raise LLMError("The model is rate limited. Try again shortly.", retryable=True) from e
        except anthropic.AuthenticationError as e:
            raise LLMError("The Anthropic API key was rejected.") from e
        except anthropic.APITimeoutError as e:
            raise LLMError("The model took too long to answer.", retryable=True) from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Couldn't reach the model provider.", retryable=True) from e
        except anthropic.APIStatusError as e:
            raise LLMError(
                f"The model provider returned an error (HTTP {e.status_code}).",
                retryable=e.status_code >= 500,
            ) from e
        if msg.stop_reason == "refusal":
            return ChatReply(
                "", msg.model, "refusal", msg.usage.input_tokens, msg.usage.output_tokens
            )
        text = "".join(block.text for block in msg.content if block.type == "text").strip()
        return ChatReply(
            text=text,
            model=msg.model,
            stop_reason=msg.stop_reason,
            input_tokens=msg.usage.input_tokens,
            output_tokens=msg.usage.output_tokens,
            cache_read_tokens=msg.usage.cache_read_input_tokens or 0,
        )


# Reasoning off where the model allows it; same table as the voice-engine's providers.py.
OPENAI_REASONING = {"gpt-5.4-mini": "none"}


class OpenAIChat:
    def __init__(self, api_key: str, *, timeout_s: float) -> None:
        self._client = (
            openai.AsyncOpenAI(api_key=api_key, timeout=timeout_s, max_retries=1)
            if api_key
            else None
        )

    async def reply(
        self, *, model: str, system: str, turns: Sequence[ChatTurn], max_tokens: int
    ) -> ChatReply:
        if self._client is None:
            raise LLMError("OPENAI_API_KEY is not set, so the test console can't call GPT models")
        messages: list[dict[str, str]] = [{"role": "system", "content": system}]
        messages += [{"role": t.role, "content": t.content} for t in turns]
        extra: dict[str, str] = {}
        if effort := OPENAI_REASONING.get(model):
            extra["reasoning_effort"] = effort
        try:
            # Plain dicts, and reasoning_effort only for models that take it.
            resp = await self._client.chat.completions.create(  # type: ignore[call-overload]
                model=model,
                messages=messages,
                max_completion_tokens=max_tokens,
                **extra,
            )
        except openai.RateLimitError as e:
            raise LLMError("The model is rate limited. Try again shortly.", retryable=True) from e
        except openai.AuthenticationError as e:
            raise LLMError("The OpenAI API key was rejected.") from e
        except openai.APITimeoutError as e:
            raise LLMError("The model took too long to answer.", retryable=True) from e
        except openai.APIConnectionError as e:
            raise LLMError("Couldn't reach the model provider.", retryable=True) from e
        except openai.APIStatusError as e:
            raise LLMError(
                f"The model provider returned an error (HTTP {e.status_code}).",
                retryable=e.status_code >= 500,
            ) from e
        choice = resp.choices[0]
        usage = resp.usage
        cached = 0
        if usage and usage.prompt_tokens_details and usage.prompt_tokens_details.cached_tokens:
            cached = usage.prompt_tokens_details.cached_tokens
        return ChatReply(
            text=(choice.message.content or "").strip(),
            model=resp.model,
            stop_reason=choice.finish_reason,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            cache_read_tokens=cached,
        )


class RoutingChat:
    """Sends each request to the vendor that serves the model (the catalog's model names)."""

    def __init__(self, anthropic_chat: ChatModel, openai_chat: ChatModel) -> None:
        self._anthropic = anthropic_chat
        self._openai = openai_chat

    async def reply(
        self, *, model: str, system: str, turns: Sequence[ChatTurn], max_tokens: int
    ) -> ChatReply:
        chat = self._openai if model.startswith("gpt-") else self._anthropic
        return await chat.reply(model=model, system=system, turns=turns, max_tokens=max_tokens)


@dataclass
class FakeChat:
    """Tests only: records each request and answers from a script (or echoes)."""

    replies: list[str] = field(default_factory=list)
    requests: list[dict[str, object]] = field(default_factory=list)
    error: LLMError | None = None

    async def reply(
        self, *, model: str, system: str, turns: Sequence[ChatTurn], max_tokens: int
    ) -> ChatReply:
        self.requests.append({"model": model, "system": system, "turns": list(turns)})
        if self.error:
            raise self.error
        text = self.replies.pop(0) if self.replies else f"echo: {turns[-1].content[-60:]}"
        return ChatReply(text, model, "end_turn", 100, 10)


def create_chat_model(settings: ApiSettings) -> ChatModel:
    return RoutingChat(
        AnthropicChat(
            settings.anthropic_api_key.get_secret_value(), timeout_s=settings.llm_timeout_s
        ),
        OpenAIChat(settings.openai_api_key.get_secret_value(), timeout_s=settings.llm_timeout_s),
    )
