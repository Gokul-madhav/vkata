"""/agent-builder: build an agent from a brief; /agents/{id}/assistant: change it by chat."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Manager, OrgContext, RedisDep, SessionDep, SettingsDep
from app.common import rate_limit
from app.common.rate_limit import Limit
from app.core.settings import ApiSettings
from app.modules.agent_builder import service
from app.modules.agent_builder.llm import BuilderModel, MeteredBuilder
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


async def _charge(
    session: AsyncSession, settings: ApiSettings, ctx: OrgContext, llm: MeteredBuilder
) -> None:
    """The model's cost in credits (billing.charge_usage), then commit."""
    await billing.charge_usage(session, settings, ctx.organization_id, llm.usage, "agent_builder")
    await session.commit()


@router.post("/agent-builder/questions", response_model=QuestionsOut)
async def builder_questions(
    body: BriefIn,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    llm: BuilderDep,
) -> QuestionsOut:
    """Options for the quick questions, tailored to the brief. Nothing is stored."""
    # A full plan is told now, not after five questions and a paid model call.
    await billing.require_agent_room(session, ctx.organization_id)
    await billing.require_credits(session, ctx.organization_id)
    await _limit(redis, settings, ctx.user.id)
    metered = MeteredBuilder(llm)
    out = await service.questions(metered, body)
    await _charge(session, settings, ctx, metered)
    return out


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
    await billing.require_credits(session, ctx.organization_id)
    await _limit(redis, settings, ctx.user.id)
    metered = MeteredBuilder(llm)
    agent, model = await service.build(session, ctx, metered, body, request)
    hours = await service.take_over_hours(session, ctx, agent, body, request)
    await _charge(session, settings, ctx, metered)  # commits the new agent too
    await session.refresh(agent)
    return BuildOut(agent=await agents.agent_out(session, agent), model=model, calendar_hours=hours)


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
    await billing.require_credits(session, ctx.organization_id)
    await _limit(redis, settings, ctx.user.id)
    agent = await agents.get_agent(session, ctx, agent_id)
    metered = MeteredBuilder(llm)
    out = await service.assist(metered, agent, body)
    await _charge(session, settings, ctx, metered)
    return out
