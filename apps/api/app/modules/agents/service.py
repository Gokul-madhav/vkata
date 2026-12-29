"""Agent drafts, publishing, version restore and the text test console."""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrgContext
from app.common.embeddings import EmbeddingError, EmbeddingProvider
from app.common.llm import ChatModel, ChatReply, ChatTurn, LLMError
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.agents import search_words
from app.modules.agents.catalog import DEFAULT_LLM, DEFAULT_TTS, TEST_CHAT_PROVIDERS, default_voice
from app.modules.agents.config import AgentConfig, publish_problems
from app.modules.agents.models import Agent, AgentVersion
from app.modules.agents.personalize import TEST_NAME, personalize
from app.modules.agents.platform import platform_providers, with_platform_providers
from app.modules.agents.prompt import (
    TEMPLATE_VERSION,
    KnowledgeSnippet,
    build_system_prompt,
    knowledge_block,
)
from app.modules.agents.schemas import (
    AgentOut,
    AgentSummary,
    AgentVersionOut,
    RetrievedChunkOut,
    TestChatRequest,
    TestChatResponse,
    TestChatUsage,
    VersionSummary,
)
from app.modules.appointments.service import calendar_note, load_org, settings_of
from app.modules.appointments.stated_hours import differences
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import service as billing
from app.modules.calls.costs import UsageItem
from app.modules.campaigns.models import Campaign
from app.modules.compliance.models import PhoneNumber
from app.modules.instant.models import InstantSetup
from app.modules.knowledge.service import has_documents, relevant, retrieve
from shared_schemas.reply_language import is_caller_text, reply_language, reply_note

CALL_CONNECTED = "(The call has connected.)"
TEST_REPLY_MAX_TOKENS = 300


def agent_not_found() -> AppError:
    return AppError("agent_not_found", "Agent not found", 404)


# ---------- config ----------


def prepare_config(raw: dict[str, Any]) -> AgentConfig:
    """Validate a config dict. Voices are filled with the default voice for any language that
    has none, and dropped for languages that were removed, so switching languages just works."""
    data = dict(raw)
    langs = data.get("languages", ["en-IN"])
    providers = data.get("providers")
    tts = providers.get("tts") if isinstance(providers, dict) else None
    tts_model = tts.get("model", DEFAULT_TTS[1]) if isinstance(tts, dict) else DEFAULT_TTS[1]
    voices = data.get("voices") or {}
    if isinstance(langs, list) and isinstance(voices, dict):
        voices = {lang: v for lang, v in voices.items() if lang in langs}
        for lang in langs:
            voice = default_voice(str(tts_model), str(lang))
            if lang not in voices and voice:
                voices[lang] = voice
        data["voices"] = voices
    try:
        return AgentConfig.model_validate(data)
    except ValidationError as e:
        details = [
            {"loc": ["body", "config", *e_["loc"]], "msg": e_["msg"], "type": e_["type"]}
            for e_ in e.errors(include_url=False, include_context=False, include_input=False)
        ]
        raise AppError(
            "validation_error", "The agent configuration is invalid", 422, details
        ) from e


def config_of(agent: Agent) -> AgentConfig:
    return AgentConfig.model_validate(agent.draft_config)


# ---------- reads ----------


async def get_agent(
    session: AsyncSession, ctx: OrgContext, agent_id: uuid.UUID, *, lock: bool = False
) -> Agent:
    stmt = select(Agent).where(
        Agent.id == agent_id,
        Agent.organization_id == ctx.organization_id,
        Agent.deleted_at.is_(None),
    )
    if lock:
        stmt = stmt.with_for_update()
    agent = (await session.execute(stmt)).scalar_one_or_none()
    if agent is None:
        raise agent_not_found()
    return agent


async def get_version(session: AsyncSession, agent: Agent, version_id: uuid.UUID) -> AgentVersion:
    version = (
        await session.execute(
            select(AgentVersion).where(
                AgentVersion.id == version_id,
                AgentVersion.agent_id == agent.id,
                AgentVersion.organization_id == agent.organization_id,
            )
        )
    ).scalar_one_or_none()
    if version is None:
        raise AppError("version_not_found", "Agent version not found", 404)
    return version


def version_summary(v: AgentVersion) -> VersionSummary:
    return VersionSummary(
        id=v.id,
        version_no=v.version_no,
        name=v.name,
        languages=list(v.languages),
        llm_model=v.llm_model,
        prompt_template_version=v.prompt_template_version,
        note=v.note,
        published_at=v.published_at,
        published_by=v.published_by,
    )


def version_out(v: AgentVersion) -> AgentVersionOut:
    return AgentVersionOut(
        **version_summary(v).model_dump(),
        agent_id=v.agent_id,
        config=AgentConfig.model_validate(v.config),
        system_prompt=v.system_prompt,
        stt_provider=v.stt_provider,
        stt_model=v.stt_model,
        llm_provider=v.llm_provider,
        tts_provider=v.tts_provider,
        tts_model=v.tts_model,
    )


def _unpublished(agent: Agent) -> bool:
    return agent.current_version_id is None or agent.published_revision != agent.draft_revision


def agent_summary(agent: Agent, version_no: int | None) -> AgentSummary:
    config = config_of(agent)
    return AgentSummary(
        id=agent.id,
        name=agent.name,
        description=config.description,
        languages=list(config.languages),
        status="published" if agent.current_version_id else "draft",
        has_unpublished_changes=_unpublished(agent),
        current_version_no=version_no,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


def hours_texts(config: AgentConfig) -> list[str]:
    """Where an agent's text may name the opening hours."""
    return [
        config.business_info,
        config.primary_objective,
        config.system_instructions,
        *config.conversation_rules,
        *(step.instructions for step in config.call_flow),
    ]


async def agent_out(session: AsyncSession, agent: Agent) -> AgentOut:
    version = (
        await session.get(AgentVersion, agent.current_version_id)
        if agent.current_version_id
        else None
    )
    config = config_of(agent)
    return AgentOut(
        **agent_summary(agent, version.version_no if version else None).model_dump(),
        config=config,
        draft_revision=agent.draft_revision,
        current_version=version_summary(version) if version else None,
        publish_problems=publish_problems(agent.name, config),
        hours_differ=differences(
            hours_texts(config), settings_of(await load_org(session, agent.organization_id))
        ),
    )


# ---------- writes ----------


async def create_agent(
    session: AsyncSession, ctx: OrgContext, name: str, config: AgentConfig, request: Request
) -> Agent:
    config = prepare_config(await with_platform_providers(session, config.model_dump()))
    agent = Agent(
        organization_id=ctx.organization_id,
        name=name,
        draft_config=config.model_dump(mode="json"),
        draft_revision=1,
        created_by=ctx.user.id,
    )
    session.add(agent)
    await session.flush()
    record(
        session,
        action=actions.AGENT_CREATED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"name": name},
        request=request,
    )
    return agent


async def update_draft(
    session: AsyncSession,
    ctx: OrgContext,
    agent: Agent,
    *,
    name: str | None,
    config_patch: dict[str, Any] | None,
    expected_revision: int | None,
    request: Request,
) -> Agent:
    if expected_revision is not None and expected_revision != agent.draft_revision:
        raise AppError(
            "draft_conflict",
            "Someone else changed this agent. Reload to see their changes.",
            409,
            {"current_revision": agent.draft_revision},
        )
    changed: list[str] = []
    # The models are the platform admin's choice: whatever a business sends is ignored.
    config_patch = {k: v for k, v in (config_patch or {}).items() if k != "providers"}
    if config_patch:
        merged = {**agent.draft_config, **config_patch}
        config = prepare_config(merged)
        new = config.model_dump(mode="json")
        changed = sorted(k for k in new if new[k] != agent.draft_config.get(k))
        agent.draft_config = new
    if name is not None and name != agent.name:
        agent.name = name
        changed.append("name")
    if changed:
        agent.draft_revision += 1
        record(
            session,
            action=actions.AGENT_UPDATED,
            entity_type="agent",
            entity_id=agent.id,
            organization_id=ctx.organization_id,
            actor_user_id=ctx.user.id,
            after={"fields": changed, "revision": agent.draft_revision},
            request=request,
        )
    return agent


async def publish(
    session: AsyncSession, ctx: OrgContext, agent: Agent, note: str | None, request: Request
) -> AgentVersion:
    """Snapshot the draft into a new immutable version. The agent row is locked by the caller,
    so two concurrent publishes get consecutive version numbers (and the unique index backs it)."""
    config = config_of(agent)
    problems = publish_problems(agent.name, config)
    if problems:
        raise AppError("agent_incomplete", "The agent isn't ready to publish", 422, problems)
    if not _unpublished(agent):
        raise AppError("no_changes", "Nothing has changed since the last published version", 409)
    last = (
        await session.execute(
            select(func.max(AgentVersion.version_no)).where(AgentVersion.agent_id == agent.id)
        )
    ).scalar_one()
    p = await platform_providers(session)
    config = config.model_copy(update={"providers": p})
    version = AgentVersion(
        organization_id=agent.organization_id,
        agent_id=agent.id,
        version_no=(last or 0) + 1,
        name=agent.name,
        config=config.model_dump(mode="json"),
        system_prompt=build_system_prompt(agent.name, config),
        prompt_template_version=TEMPLATE_VERSION,
        languages=list(config.languages),
        stt_provider=p.stt.provider,
        stt_model=p.stt.model,
        llm_provider=p.llm.provider,
        llm_model=p.llm.model,
        tts_provider=p.tts.provider,
        tts_model=p.tts.model,
        note=note or None,
        published_by=ctx.user.id,
    )
    session.add(version)
    await session.flush()
    agent.current_version_id = version.id
    agent.published_revision = agent.draft_revision
    record(
        session,
        action=actions.AGENT_PUBLISHED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"version_no": version.version_no, "version_id": version.id},
        request=request,
    )
    return version


ACTIVE_CAMPAIGN = ("scheduled", "running", "paused", "stopping")


async def require_not_in_use(session: AsyncSession, ctx: OrgContext, agent: Agent) -> None:
    """Refuse, naming everything the owner has to stop first."""
    campaigns = (
        await session.scalars(
            select(Campaign.name)
            .where(
                Campaign.organization_id == ctx.organization_id,
                Campaign.agent_id == agent.id,
                Campaign.kind == "list",
                Campaign.deleted_at.is_(None),
                Campaign.status.in_(ACTIVE_CAMPAIGN),
            )
            .order_by(Campaign.created_at)
        )
    ).all()
    leads = await session.scalar(
        select(InstantSetup.id).where(
            InstantSetup.organization_id == ctx.organization_id,
            InstantSetup.agent_id == agent.id,
            InstantSetup.live.is_(True),
        )
    )
    numbers = (
        (
            await session.scalars(
                select(PhoneNumber.e164).where(
                    PhoneNumber.organization_id == ctx.organization_id,
                    PhoneNumber.inbound_agent_id == agent.id,
                    PhoneNumber.status == "active",
                )
            )
        ).all()
        if agent.current_version_id  # an unpublished agent answers nobody
        else []
    )
    todo = []
    if campaigns:
        shown = ", ".join(f"“{n}”" for n in campaigns[:3])
        more = f" and {len(campaigns) - 3} more" if len(campaigns) > 3 else ""
        todo.append(f"stop the campaign {shown}{more}")
    if leads:
        todo.append("switch off Take leads (Instant leads tab)")
    if numbers:
        todo.append(f"untick {', '.join(numbers)} (Incoming calls tab)")
    if todo:
        raise AppError(
            "agent_in_use",
            f"{agent.name} is still working. Before you delete it: {'; '.join(todo)}.",
            409,
            {"campaigns": list(campaigns), "leads": bool(leads), "numbers": list(numbers)},
        )


async def restore_version(
    session: AsyncSession, ctx: OrgContext, agent: Agent, version: AgentVersion, request: Request
) -> Agent:
    """Copy a published version back into the draft (the version itself is untouched)."""
    agent.draft_config = dict(version.config)
    agent.name = version.name
    agent.draft_revision += 1
    record(
        session,
        action=actions.AGENT_RESTORED,
        entity_type="agent",
        entity_id=agent.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"version_no": version.version_no, "revision": agent.draft_revision},
        request=request,
    )
    return agent


# ---------- test console ----------


def _turns(greeting: str, messages: list[ChatTurn]) -> list[ChatTurn]:
    """The conversation as the model sees it on a call: the call connects, the agent greets,
    then the console's messages. Consecutive turns of one role are merged."""
    turns = [ChatTurn("user", CALL_CONNECTED)]
    if greeting:
        turns.append(ChatTurn("assistant", greeting))
    for m in messages:
        if turns[-1].role == m.role:
            turns[-1] = ChatTurn(m.role, f"{turns[-1].content}\n{m.content}")
        else:
            turns.append(m)
    return turns


def _say_which_language(turns: list[ChatTurn], languages: Sequence[str]) -> list[ChatTurn]:
    """Every caller message says which language to answer in, decided in code as on a call.
    A message always gets the same line, so earlier turns stay in the model's prompt cache."""
    current, said, out = languages[0], "", []
    for turn in turns:
        if turn.role == "user" and is_caller_text(turn.content):
            current = reply_language(turn.content, languages, current)
            out.append(
                ChatTurn("user", f"{turn.content}\n{reply_note(current, said, turn.content)}")
            )
        else:
            if turn.role == "assistant":
                said = turn.content
            out.append(turn)
    return out


def _token_items(reply: ChatReply, source: str) -> list[UsageItem]:
    return [
        UsageItem("llm_input_tokens", Decimal(reply.input_tokens), source),
        UsageItem("llm_output_tokens", Decimal(reply.output_tokens), source),
        UsageItem("llm_cache_read_tokens", Decimal(reply.cache_read_tokens), source),
    ]


async def test_chat(
    session: AsyncSession,
    ctx: OrgContext,
    agent: Agent,
    body: TestChatRequest,
    *,
    embedder: EmbeddingProvider,
    chat: ChatModel,
    settings: ApiSettings,
) -> TestChatResponse:
    if body.messages[-1].role != "user":
        raise AppError("last_message_not_user", "The last message must be from the caller", 422)
    if body.version_id is not None:
        version = await get_version(session, agent, body.version_id)
        config = AgentConfig.model_validate(version.config)
        system, template, version_no = (
            version.system_prompt,
            version.prompt_template_version,
            version.version_no,
        )
    else:
        config = config_of(agent)
        system, template, version_no = (
            build_system_prompt(agent.name, config),
            TEMPLATE_VERSION,
            None,
        )
    await billing.require_credits(session, ctx.organization_id)  # a reply uses credits
    # {{name}} -> a sample name, as a real caller would hear it (agents/personalize.py).
    system, personal = personalize(system, {"greeting": config.greeting}, TEST_NAME)
    config = config.model_copy(update={"greeting": personal["greeting"]})
    # The hours in the text may be old; on a call the agent looks in the real calendar.
    system += await calendar_note(session, await load_org(session, ctx.organization_id))
    llm = (await platform_providers(session)).llm
    # Some models only run in the voice engine; the text console then uses the default one.
    model = llm.model if llm.provider in TEST_CHAT_PROVIDERS else DEFAULT_LLM[1]

    asked = [ChatTurn(m.role, m.content) for m in body.messages]
    query, searching = asked[-1].content, None
    queries = [query]
    if search_words.needed(query, config.languages) and await has_documents(
        session, ctx.organization_id, agent.id
    ):
        words, searching = await search_words.english_search_words(chat, asked)
        queries.append(words)
    retrieval_error: str | None = None
    try:
        found = await retrieve(
            session,
            embedder,
            organization_id=ctx.organization_id,
            agent_id=agent.id,
            queries=queries,
            k=settings.knowledge_top_k,
        )
    except EmbeddingError as e:
        found, retrieval_error = [], str(e)
    used = relevant(found, settings.knowledge_min_score)
    used_ids = {c.chunk_id for c in used}

    turns = _turns(config.greeting, asked)
    turns = _say_which_language(turns, config.languages or ["en-IN"])
    block = knowledge_block([KnowledgeSnippet(c.document_title, c.content) for c in used])
    if block:
        turns[-1] = ChatTurn("user", f"{block}\n\n{turns[-1].content}")

    started = time.perf_counter()
    try:
        reply = await chat.reply(
            model=model, system=system, turns=turns, max_tokens=TEST_REPLY_MAX_TOKENS
        )
    except LLMError as e:
        raise AppError("llm_error", str(e), 503 if e.retryable else 502) from e
    latency_ms = round((time.perf_counter() - started) * 1000)
    source = f"{llm.provider if llm.provider in TEST_CHAT_PROVIDERS else DEFAULT_LLM[0]}:{model}"
    used_tokens = _token_items(reply, source)
    if searching is not None:
        used_tokens += _token_items(searching, ":".join(DEFAULT_LLM))
    credits = await billing.charge_usage(
        session, settings, ctx.organization_id, used_tokens, "test_chat"
    )
    await session.commit()
    text = reply.text
    if reply.stop_reason == "refusal" and not text:
        text = "(The model declined to answer this message.)"
    return TestChatResponse(
        reply=text,
        stop_reason=reply.stop_reason,
        model=reply.model,
        prompt_template_version=template,
        version_no=version_no,
        retrieved=[
            RetrievedChunkOut(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_title=c.document_title,
                seq=c.seq,
                content=c.content,
                score=c.score,
                used=c.chunk_id in used_ids,
            )
            for c in found
        ],
        retrieval_error=retrieval_error,
        usage=TestChatUsage(
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            cache_read_tokens=reply.cache_read_tokens,
        ),
        credits=float(credits),
        latency_ms=latency_ms,
    )
