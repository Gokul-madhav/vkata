"""/agent-builder: build an agent from a brief; /agents/{id}/assistant: change it by chat."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.deps import Manager, RedisDep, SessionDep, SettingsDep
from app.common import rate_limit
from app.common.rate_limit import Limit
from app.core.settings import ApiSettings
from app.modules.agent_builder import service
from app.modules.agent_builder.llm import BuilderModel
from app.modules.agent_builder.schemas import (
    AssistIn,
    AssistOut,
    BriefIn,
    BuildIn,
    BuildOut,
    QuestionsOut,
)
from app.modules.agents import service as agents
from app.modules.billing import service as billing

router = APIRouter(tags=["agent-builder"])


def get_builder(request: Request) -> BuilderModel:
    builder: BuilderModel = request.app.state.agent_builder
    return builder


BuilderDep = Annotated[BuilderModel, Depends(get_builder)]


async def _limit(redis: RedisDep, settings: ApiSettings, user_id: uuid.UUID) -> None:
    # Each request is a paid model call.
    await rate_limit.hit(
        redis, Limit.parse("agent_builder_user", settings.rate_agent_builder_user), str(user_id)
    )


@router.post("/agent-builder/questions", response_model=QuestionsOut)
async def builder_questions(
    body: BriefIn, ctx: Manager, settings: SettingsDep, redis: RedisDep, llm: BuilderDep
) -> QuestionsOut:
    """Options for the quick questions, tailored to the brief. Nothing is stored."""
    await _limit(redis, settings, ctx.user.id)
    return await service.questions(llm, body)


@router.post("/agent-builder/build", response_model=BuildOut, status_code=201)
async def builder_build(
    body: BuildIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    llm: BuilderDep,
    request: Request,
) -> BuildOut:
    """Writes the whole agent and saves it as a new draft (not published)."""
    await billing.require_agent_room(session, ctx.organization_id)  # before paying for the call
    await _limit(redis, settings, ctx.user.id)
    agent, model = await service.build(session, ctx, llm, body, request)
    await session.commit()
    await session.refresh(agent)
    return BuildOut(agent=await agents.agent_out(session, agent), model=model)


@router.post("/agents/{agent_id}/assistant", response_model=AssistOut)
async def agent_assistant(
    agent_id: uuid.UUID,
    body: AssistIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    llm: BuilderDep,
) -> AssistOut:
    """Turns a change request into a proposal. Nothing is saved: the client applies the
    proposal with PATCH /agents/{id} and `expected_revision`, so the normal checks and audit
    log apply."""
    await _limit(redis, settings, ctx.user.id)
    agent = await agents.get_agent(session, ctx, agent_id)
    return await service.assist(llm, agent, body)
