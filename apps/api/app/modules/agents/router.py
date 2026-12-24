"""/agents: CRUD over drafts, publishing, versions and the text test console."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import (
    Admin,
    ChatDep,
    EmbedderDep,
    Manager,
    RedisDep,
    SessionDep,
    SettingsDep,
    Viewer,
)
from app.common import rate_limit
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.common.rate_limit import Limit
from app.core.errors import AppError
from app.modules.agents import service
from app.modules.agents.catalog import catalog
from app.modules.agents.config import publish_problems
from app.modules.agents.models import Agent, AgentVersion
from app.modules.agents.personalize import TEST_NAME, personalize
from app.modules.agents.platform import platform_providers, with_platform_providers
from app.modules.agents.prompt import TEMPLATE_VERSION, build_system_prompt
from app.modules.agents.schemas import (
    AgentCreate,
    AgentOut,
    AgentSummary,
    AgentUpdate,
    AgentVersionOut,
    PromptPreview,
    PublishRequest,
    TestChatRequest,
    TestChatResponse,
    VersionSummary,
)
from app.modules.agents.voice_test import TEST_TICKET_PREFIX, new_test_ticket
from app.modules.appointments.service import load_org, today_note
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import service as billing
from app.modules.inbound import service as inbound
from app.modules.instant import service as instant

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/catalog")
async def get_catalog(_: Viewer, session: SessionDep) -> dict[str, Any]:
    """Languages and voices an agent may use. The models are the platform's choice, not listed."""
    return catalog((await platform_providers(session)).model_dump())


@router.get("", response_model=Page[AgentSummary])
async def list_agents(
    ctx: Viewer, session: SessionDep, paging: Annotated[PageParams, Depends(page_params)]
) -> Page[AgentSummary]:
    stmt = (
        select(Agent, AgentVersion.version_no)
        .outerjoin(AgentVersion, AgentVersion.id == Agent.current_version_id)
        .where(Agent.organization_id == ctx.organization_id, Agent.deleted_at.is_(None))
    )
    stmt = apply_keyset(stmt, paging, Agent.created_at, Agent.id, descending=True)
    rows = list((await session.execute(stmt)).all())
    page, cursor = split_page(rows, paging, lambda r: (r[0].created_at, r[0].id))
    return Page(items=[service.agent_summary(a, no) for a, no in page], next_cursor=cursor)


@router.post("", response_model=AgentOut, status_code=201)
async def create_agent(
    body: AgentCreate, ctx: Manager, session: SessionDep, request: Request
) -> AgentOut:
    await billing.require_agent_room(session, ctx.organization_id)  # Phase 9 plan limit
    agent = await service.create_agent(session, ctx, body.name, body.config, request)
    await session.commit()
    await session.refresh(agent)
    return await service.agent_out(session, agent)


@router.get("/{agent_id}", response_model=AgentOut)
async def get_agent(agent_id: uuid.UUID, ctx: Viewer, session: SessionDep) -> AgentOut:
    return await service.agent_out(session, await service.get_agent(session, ctx, agent_id))


@router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: uuid.UUID, body: AgentUpdate, ctx: Manager, session: SessionDep, request: Request
) -> AgentOut:
    agent = await service.get_agent(session, ctx, agent_id, lock=True)
    await service.update_draft(
        session,
        ctx,
        agent,
        name=body.name,
        config_patch=body.config,
        expected_revision=body.expected_revision,
        request=request,
    )
    await session.commit()
    await session.refresh(agent)
    return await service.agent_out(session, agent)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(
    agent_id: uuid.UUID, ctx: Admin, session: SessionDep, request: Request
) -> Response:
    """Soft delete. Its versions stay (calls will reference them); it disappears from lists.
    Refused while it still calls or answers people: deleting must not leave calls going."""
    agent = await service.get_agent(session, ctx, agent_id, lock=True)
    await service.require_not_in_use(session, ctx, agent)
    agent.deleted_at = datetime.now(UTC)
    await instant.agent_deleted(session, ctx, agent)
    await inbound.agent_deleted(session, ctx, agent)
    record(
        session,
        action=actions.AGENT_DELETED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={"name": agent.name},
        request=request,
    )
    await session.commit()
    return Response(status_code=204)


@router.get("/{agent_id}/prompt", response_model=PromptPreview)
async def preview_prompt(agent_id: uuid.UUID, ctx: Viewer, session: SessionDep) -> PromptPreview:
    """The system prompt the current draft would publish with."""
    agent = await service.get_agent(session, ctx, agent_id)
    return PromptPreview(
        system_prompt=build_system_prompt(agent.name, service.config_of(agent)),
        prompt_template_version=TEMPLATE_VERSION,
    )


@router.post("/{agent_id}/publish", response_model=AgentVersionOut, status_code=201)
async def publish_agent(
    agent_id: uuid.UUID, body: PublishRequest, ctx: Manager, session: SessionDep, request: Request
) -> AgentVersionOut:
    agent = await service.get_agent(session, ctx, agent_id, lock=True)
    version = await service.publish(session, ctx, agent, body.note, request)
    await session.commit()
    return service.version_out(version)


@router.get("/{agent_id}/versions", response_model=Page[VersionSummary])
async def list_versions(
    agent_id: uuid.UUID, ctx: Viewer, session: SessionDep
) -> Page[VersionSummary]:
    agent = await service.get_agent(session, ctx, agent_id)
    versions = (
        await session.execute(
            select(AgentVersion)
            .where(AgentVersion.agent_id == agent.id)
            .order_by(AgentVersion.version_no.desc())
            .limit(200)
        )
    ).scalars()
    return Page(items=[service.version_summary(v) for v in versions])


@router.get("/{agent_id}/versions/{version_id}", response_model=AgentVersionOut)
async def get_version(
    agent_id: uuid.UUID, version_id: uuid.UUID, ctx: Viewer, session: SessionDep
) -> AgentVersionOut:
    agent = await service.get_agent(session, ctx, agent_id)
    return service.version_out(await service.get_version(session, agent, version_id))


@router.post("/{agent_id}/versions/{version_id}/restore", response_model=AgentOut)
async def restore_version(
    agent_id: uuid.UUID, version_id: uuid.UUID, ctx: Manager, session: SessionDep, request: Request
) -> AgentOut:
    agent = await service.get_agent(session, ctx, agent_id, lock=True)
    version = await service.get_version(session, agent, version_id)
    await service.restore_version(session, ctx, agent, version, request)
    await session.commit()
    await session.refresh(agent)
    return await service.agent_out(session, agent)


@router.post("/{agent_id}/test/chat", response_model=TestChatResponse)
async def test_chat(
    agent_id: uuid.UUID,
    body: TestChatRequest,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    embedder: EmbedderDep,
    chat: ChatDep,
) -> TestChatResponse:
    """One reply from the agent's LLM for a typed conversation, with the knowledge chunks it
    was given. Nothing is stored. Rate-limited per user because each call costs money."""
    await rate_limit.hit(
        redis, Limit.parse("test_chat_user", settings.rate_test_chat_user), str(ctx.user.id)
    )
    agent = await service.get_agent(session, ctx, agent_id)
    return await service.test_chat(
        session, ctx, agent, body, embedder=embedder, chat=chat, settings=settings
    )


class VoiceTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: uuid.UUID | None = None  # None = the current draft


class VoiceTestSession(BaseModel):
    ws_url: str
    ticket: str
    expires_in_s: int


@router.post("/{agent_id}/test/voice-session", response_model=VoiceTestSession)
async def voice_test_session(
    agent_id: uuid.UUID,
    body: VoiceTestRequest,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
) -> VoiceTestSession:
    """A single-use ticket for a browser voice test (Phase 6): the browser opens
    `{ws_url}/ws/browser-test?ticket=...` and talks to the real pipeline with the draft (or a
    version). Nothing is dialled or stored except the credits the AI services used, charged when
    it ends (internal test-usage). Rate-limited like the text console."""
    await rate_limit.hit(
        redis, Limit.parse("test_chat_user", settings.rate_test_chat_user), str(ctx.user.id)
    )
    agent = await service.get_agent(session, ctx, agent_id)
    if body.version_id is not None:
        version = await service.get_version(session, agent, body.version_id)
        config, system, version_no = version.config, version.system_prompt, version.version_no
    else:
        draft = service.config_of(agent)
        config = draft.model_dump(mode="json")
        system, version_no = build_system_prompt(agent.name, draft), None
        problems = [
            p
            for p in publish_problems(agent.name, draft)
            if "voice" in p.lower() or "language" in p.lower()
        ]
        if problems:
            raise AppError("not_ready", " ".join(problems), 422)
    # A test has no contact: {{name}} becomes a sample name, as a real caller would hear it.
    system, config = personalize(system, config, TEST_NAME)
    system += today_note(await load_org(session, ctx.organization_id))
    config = await with_platform_providers(session, config)
    await billing.require_credits(session, ctx.organization_id)  # the test uses credits
    ticket = new_test_ticket()
    payload = {
        "organization_id": str(ctx.organization_id),
        "agent_id": str(agent.id),
        "agent_version_id": str(body.version_id) if body.version_id else None,
        "version_no": version_no,
        "name": agent.name,
        "system_prompt": system,
        "config": config,
        "test_id": str(uuid.uuid4()),  # the test is charged once
    }
    await redis.set(
        TEST_TICKET_PREFIX + ticket,
        json.dumps(payload),
        ex=settings.voice_test_ticket_ttl_s,
    )
    return VoiceTestSession(
        ws_url=settings.browser_voice_ws_url.rstrip("/"),
        ticket=ticket,
        expires_in_s=settings.voice_test_ticket_ttl_s,
    )
