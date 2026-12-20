"""POST /api/v1/assistant/chat: the in-app assistant (chat bubble).

The browser sends the conversation as plain text turns plus the page it is on; the api runs
the model with read-only tools under the user's own role and tenant, and answers with the
reply and browser actions (open a page, or a button that asks the user to confirm a change).
Nothing is stored: the conversation lives in the browser.
"""

from __future__ import annotations

import json
import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import RedisDep, SessionDep, SettingsDep, Viewer
from app.common import rate_limit
from app.common.rate_limit import Limit
from app.core.errors import AppError
from app.modules.agent_builder.llm import add_usage
from app.modules.assistant import tools
from app.modules.assistant.llm import AssistantError, AssistantModel
from app.modules.billing import service as billing
from app.modules.calls.costs import UsageItem

log = logging.getLogger(__name__)
router = APIRouter(prefix="/assistant", tags=["assistant"])

MAX_ROUNDS = 6  # tool rounds per question


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=4000)]


class ChatIn(BaseModel):
    messages: Annotated[list[ChatTurn], Field(min_length=1, max_length=30)]
    page: Annotated[str, StringConstraints(max_length=200)] = "/"


class ChatAction(BaseModel):
    type: Literal["navigate", "confirm"]
    label: str
    to: str | None = None
    action: str | None = None
    id: str | None = None


class ChatOut(BaseModel):
    reply: str
    actions: list[ChatAction]


def _model(request: Request) -> AssistantModel:
    m: AssistantModel = request.app.state.assistant
    return m


@router.post("/chat", response_model=ChatOut)
async def chat(
    body: ChatIn,
    ctx: Viewer,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    request: Request,
) -> ChatOut:
    await rate_limit.hit(
        redis, Limit.parse("assistant_user", settings.rate_assistant_user), str(ctx.user.id)
    )
    await billing.require_credits(session, ctx.organization_id)
    turns = [t for t in body.messages if t.content.strip()]
    if not turns or turns[-1].role != "user":
        raise AppError("invalid_chat", "The last message must be the user's question.", 422)
    while turns[0].role != "user":  # the first message must be the user's
        turns.pop(0)
    messages: list[dict[str, Any]] = [{"role": t.role, "content": t.content} for t in turns]
    who = ctx.user.full_name or "the user"
    context = (
        f"\n\nNow: {who} (role: {ctx.role.value}) is on the page {body.page[:200]!r}. "
        "Viewers can look but not change things; managers and above can build, publish and call."
    )
    llm = _model(request)
    org_id = ctx.organization_id
    actions: list[dict[str, Any]] = []
    reply = ""
    usage: list[UsageItem] = []
    for _ in range(MAX_ROUNDS):
        try:
            turn = await llm.turn(
                system=tools.GUIDE + context, messages=messages, tools=tools.TOOLS
            )
        except AssistantError as e:
            raise AppError("assistant_failed", str(e), 502) from e
        usage = add_usage(
            usage, turn.model, turn.input_tokens, turn.output_tokens, turn.cached_tokens
        )
        if not turn.tool_calls:
            reply = turn.text
            break
        messages.append({"role": "assistant", "content": turn.content})
        results: list[dict[str, Any]] = []
        for call in turn.tool_calls:
            try:
                out = await tools.run(session, ctx, call.name, call.input, actions)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "content": json.dumps(out, ensure_ascii=False, default=str)[:12_000],
                    }
                )
            except tools.ToolFailed as e:
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": call.id,
                        "content": str(e),
                        "is_error": True,
                    }
                )
        results.append({"type": "text", "text": tools.REMINDER})
        messages.append({"role": "user", "content": results})  # all results in one message
    else:
        reply = turn.text or "That took too many steps. Could you ask in a simpler way?"
    await session.rollback()  # read-only: nothing to keep
    await billing.charge_usage(session, settings, org_id, usage, "assistant")
    await session.commit()
    if not reply:
        reply = "Done." if actions else "Sorry, I couldn't find an answer to that."
    # The same page twice is one button.
    seen: set[tuple[str, str]] = set()
    unique = []
    for a in actions:
        k = (a["type"], a.get("to") or f"{a.get('action')}:{a.get('id')}")
        if k not in seen:
            seen.add(k)
            unique.append(ChatAction(**a))
    return ChatOut(reply=reply, actions=unique[:4])
