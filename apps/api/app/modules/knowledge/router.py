"""/agents/{id}/knowledge: upload files, add FAQs, watch processing, search."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    EmbedderDep,
    Manager,
    OrgContext,
    SessionDep,
    SettingsDep,
    StorageDep,
    TasksDep,
    Viewer,
)
from app.common.embeddings import EmbeddingError
from app.common.pagination import Page, PageParams, apply_keyset, page_params, split_page
from app.common.storage import StorageError
from app.common.tasks import PROCESS_DOCUMENT, TaskQueue
from app.core.errors import AppError
from app.modules.agents.service import get_agent
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.knowledge.extraction import RejectedFile, safe_filename, sniff
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeDocument
from app.modules.knowledge.service import FileScanner, faq_text, retrieve

log = logging.getLogger(__name__)
router = APIRouter(prefix="/agents/{agent_id}/knowledge", tags=["knowledge"])

STUCK_AFTER = timedelta(minutes=15)


class KnowledgeDocOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    kind: Literal["file", "faq"]
    title: str
    filename: str | None
    mime: str | None
    size_bytes: int | None
    faq_question: str | None
    faq_answer: str | None
    status: Literal["uploaded", "processing", "ready", "failed"]
    error: str | None
    chunk_count: int
    processed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FaqCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    k: int = Field(default=5, ge=1, le=20)


class SearchHit(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    seq: int
    content: str
    score: float


class SearchResult(BaseModel):
    items: list[SearchHit]


def doc_out(d: KnowledgeDocument) -> KnowledgeDocOut:
    return KnowledgeDocOut.model_validate(d, from_attributes=True)


def _enqueue(tasks: TaskQueue, doc: KnowledgeDocument) -> None:
    """After commit. If the broker is down the document stays `uploaded`; Reprocess retries."""
    try:
        tasks.enqueue(PROCESS_DOCUMENT, str(doc.organization_id), str(doc.id))
    except Exception:
        log.exception("could not enqueue knowledge processing", extra={"document_id": str(doc.id)})


async def _get_doc(
    session: SessionDep, ctx: OrgContext, agent_id: uuid.UUID, doc_id: uuid.UUID
) -> KnowledgeDocument:
    doc = (
        await session.execute(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.id == doc_id,
                KnowledgeDocument.agent_id == agent_id,
                KnowledgeDocument.organization_id == ctx.organization_id,
                KnowledgeDocument.deleted_at.is_(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if doc is None:
        raise AppError("document_not_found", "Document not found", 404)
    return doc


def _duplicate() -> AppError:
    return AppError(
        "duplicate_document", "This agent already has a document with this content", 409
    )


@router.get("", response_model=Page[KnowledgeDocOut])
async def list_documents(
    agent_id: uuid.UUID,
    ctx: Viewer,
    session: SessionDep,
    paging: Annotated[PageParams, Depends(page_params)],
) -> Page[KnowledgeDocOut]:
    agent = await get_agent(session, ctx, agent_id)
    stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.organization_id == ctx.organization_id,
        KnowledgeDocument.agent_id == agent.id,
        KnowledgeDocument.deleted_at.is_(None),
    )
    stmt = apply_keyset(
        stmt, paging, KnowledgeDocument.created_at, KnowledgeDocument.id, descending=True
    )
    rows = list((await session.execute(stmt)).scalars().all())
    page, cursor = split_page(rows, paging, lambda d: (d.created_at, d.id))
    return Page(items=[doc_out(d) for d in page], next_cursor=cursor)


@router.post("/uploads", response_model=KnowledgeDocOut, status_code=201)
async def upload_document(
    agent_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    settings: SettingsDep,
    storage: StorageDep,
    tasks: TasksDep,
    request: Request,
    file: Annotated[UploadFile, File(description="PDF, DOCX or TXT")],
    title: Annotated[str | None, Form(max_length=255)] = None,
) -> KnowledgeDocOut:
    agent = await get_agent(session, ctx, agent_id)
    limit = settings.knowledge_max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(
            "file_too_large", f"Files can be at most {settings.knowledge_max_upload_mb} MB", 413
        )
    if not data:
        raise AppError("empty_file", "The file is empty", 422)
    filename = safe_filename(file.filename or "document")
    try:
        mime = sniff(data, filename)
    except RejectedFile as e:
        raise AppError("unsupported_file", str(e), 415) from e
    scanner: FileScanner = request.app.state.file_scanner
    reason = await asyncio.to_thread(scanner.scan, data, filename)
    if reason:
        raise AppError(
            "file_rejected", f"The file was rejected by the virus scanner: {reason}", 422
        )

    sha = hashlib.sha256(data).hexdigest()
    doc_id = uuid.uuid4()
    key = f"orgs/{ctx.organization_id}/agents/{agent.id}/knowledge/{doc_id}/{filename}"
    doc = KnowledgeDocument(
        id=doc_id,
        organization_id=ctx.organization_id,
        agent_id=agent.id,
        kind="file",
        title=(title or "").strip() or filename,
        filename=filename,
        s3_key=key,
        mime=mime,
        size_bytes=len(data),
        sha256=sha,
        status="uploaded",
        created_by=ctx.user.id,
    )
    session.add(doc)
    try:
        await session.flush()
    except IntegrityError as e:
        raise _duplicate() from e
    try:
        await asyncio.to_thread(storage.put_bytes, key, data, mime)
    except (StorageError, OSError) as e:
        log.exception("knowledge upload to storage failed")
        raise AppError("storage_unavailable", "The file couldn't be stored. Try again.", 503) from e
    record(
        session,
        action=actions.KNOWLEDGE_UPLOADED,
        entity_type="knowledge_document",
        entity_id=doc.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"agent_id": agent.id, "filename": filename, "size_bytes": len(data), "mime": mime},
        request=request,
    )
    await session.commit()
    _enqueue(tasks, doc)
    return doc_out(doc)


@router.post("/faqs", response_model=KnowledgeDocOut, status_code=201)
async def create_faq(
    agent_id: uuid.UUID,
    body: FaqCreate,
    ctx: Manager,
    session: SessionDep,
    tasks: TasksDep,
    request: Request,
) -> KnowledgeDocOut:
    agent = await get_agent(session, ctx, agent_id)
    content = faq_text(body.question, body.answer)
    doc = KnowledgeDocument(
        organization_id=ctx.organization_id,
        agent_id=agent.id,
        kind="faq",
        title=body.question[:255],
        faq_question=body.question,
        faq_answer=body.answer,
        sha256=hashlib.sha256(content.encode()).hexdigest(),
        status="uploaded",
        created_by=ctx.user.id,
    )
    session.add(doc)
    try:
        await session.flush()
    except IntegrityError as e:
        raise _duplicate() from e
    record(
        session,
        action=actions.KNOWLEDGE_FAQ_CREATED,
        entity_type="knowledge_document",
        entity_id=doc.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        after={"agent_id": agent.id},
        request=request,
    )
    await session.commit()
    _enqueue(tasks, doc)
    return doc_out(doc)


@router.get("/{doc_id}", response_model=KnowledgeDocOut)
async def get_document(
    agent_id: uuid.UUID, doc_id: uuid.UUID, ctx: Viewer, session: SessionDep
) -> KnowledgeDocOut:
    return doc_out(await _get_doc(session, ctx, agent_id, doc_id))


@router.post("/{doc_id}/reprocess", response_model=KnowledgeDocOut)
async def reprocess_document(
    agent_id: uuid.UUID,
    doc_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    tasks: TasksDep,
    request: Request,
) -> KnowledgeDocOut:
    doc = await _get_doc(session, ctx, agent_id, doc_id)
    if doc.status == "processing" and datetime.now(UTC) - doc.updated_at < STUCK_AFTER:
        raise AppError("document_processing", "The document is being processed right now", 409)
    doc.status, doc.error = "uploaded", None
    record(
        session,
        action=actions.KNOWLEDGE_REPROCESSED,
        entity_type="knowledge_document",
        entity_id=doc.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        request=request,
    )
    await session.commit()
    await session.refresh(doc)
    _enqueue(tasks, doc)
    return doc_out(doc)


@router.delete("/{doc_id}", status_code=204)
async def delete_document(
    agent_id: uuid.UUID,
    doc_id: uuid.UUID,
    ctx: Manager,
    session: SessionDep,
    storage: StorageDep,
    request: Request,
) -> Response:
    """The agent stops using it at once (chunks deleted); the row stays as a record."""
    doc = await _get_doc(session, ctx, agent_id, doc_id)
    doc.deleted_at = datetime.now(UTC)
    await session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id))
    key = doc.s3_key
    record(
        session,
        action=actions.KNOWLEDGE_DELETED,
        entity_type="knowledge_document",
        entity_id=doc.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={"title": doc.title, "kind": doc.kind},
        request=request,
    )
    await session.commit()
    if key:
        try:
            await asyncio.to_thread(storage.delete, key)
        except Exception:
            log.exception(
                "knowledge file delete failed; object left in storage",
                extra={"document_id": str(doc_id)},
            )
    return Response(status_code=204)


@router.post("/search", response_model=SearchResult)
async def search(
    agent_id: uuid.UUID,
    body: SearchRequest,
    ctx: Manager,
    session: SessionDep,
    embedder: EmbedderDep,
) -> SearchResult:
    agent = await get_agent(session, ctx, agent_id)
    try:
        hits = await retrieve(
            session,
            embedder,
            organization_id=ctx.organization_id,
            agent_id=agent.id,
            queries=[body.query],
            k=body.k,
        )
    except EmbeddingError as e:
        raise AppError("embedding_unavailable", str(e), 503) from e
    return SearchResult(items=[SearchHit.model_validate(h, from_attributes=True) for h in hits])
