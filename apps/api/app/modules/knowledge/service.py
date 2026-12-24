"""Knowledge processing (run by the worker) and retrieval (used by the test console and the
voice-engine's internal API).

Processing is idempotent: a redelivered task (worker crash, `acks_late`) replaces the chunks of
the document instead of adding a second set.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import Row, delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.common.embeddings import EmbeddingError, EmbeddingProvider
from app.common.storage import ObjectStorage, StorageError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.knowledge.extraction import Chunk, ExtractionError, chunk_text, extract_text
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeDocument

log = logging.getLogger(__name__)


# ---------- virus-scan hook ----------


class FileScanner(Protocol):
    def scan(self, data: bytes, filename: str) -> str | None:
        """None = clean; otherwise a short reason the file was rejected."""


class NoScanner:
    """No scanner is configured yet (master prompt: "virus-scan hook"). Replace with ClamAV or
    a cloud scanner before accepting files from untrusted tenants in production."""

    def scan(self, data: bytes, filename: str) -> str | None:
        return None


# ---------- processing ----------


def faq_text(question: str, answer: str) -> str:
    return f"Question: {question.strip()}\nAnswer: {answer.strip()}"


async def process_document(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    embedder: EmbeddingProvider,
    settings: ApiSettings,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
) -> str:
    """Extract, chunk, embed and store one document. Returns the final status (or `skipped`)."""
    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        doc = (
            await session.execute(
                select(KnowledgeDocument)
                .where(KnowledgeDocument.id == document_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if doc is None or doc.deleted_at is not None:
            log.info("knowledge document gone, skipping", extra={"document_id": str(document_id)})
            return "skipped"
        doc.status, doc.error = "processing", None
        kind, key, mime = doc.kind, doc.s3_key, doc.mime
        question, answer = doc.faq_question, doc.faq_answer
        await session.commit()

    try:
        if kind == "faq":
            chunks = [Chunk(0, faq_text(question or "", answer or ""))]
        else:
            if not key or not mime:
                raise ExtractionError("The uploaded file is missing.")
            data = await asyncio.to_thread(storage.get_bytes, key)
            content = await asyncio.to_thread(
                extract_text,
                data,
                mime,
                max_pages=settings.knowledge_max_pages,
                max_chars=settings.knowledge_max_chars,
            )
            chunks = chunk_text(
                content,
                size=settings.knowledge_chunk_chars,
                overlap=settings.knowledge_chunk_overlap,
            )
        embedded = await embedder.embed([c.content for c in chunks])
    except (ExtractionError, EmbeddingError) as e:
        return await _fail(sessionmaker, organization_id, document_id, str(e))
    except StorageError:
        log.exception("knowledge file unreadable", extra={"document_id": str(document_id)})
        return await _fail(
            sessionmaker, organization_id, document_id, "The file couldn't be read from storage."
        )
    except Exception:
        log.exception("knowledge processing crashed", extra={"document_id": str(document_id)})
        await _fail(sessionmaker, organization_id, document_id, "Processing failed unexpectedly.")
        raise

    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        doc = (
            await session.execute(
                select(KnowledgeDocument)
                .where(KnowledgeDocument.id == document_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if doc is None or doc.deleted_at is not None:
            return "skipped"  # deleted while we were embedding
        await session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id))
        session.add_all(
            KnowledgeChunk(
                organization_id=organization_id,
                agent_id=doc.agent_id,
                document_id=doc.id,
                seq=chunk.seq,
                content=chunk.content,
                embedding=vector,
                embedding_model=embedded.model,
                token_count=chunk.token_estimate,
            )
            for chunk, vector in zip(chunks, embedded.vectors, strict=True)
        )
        doc.status, doc.error = "ready", None
        doc.chunk_count = len(chunks)
        doc.embedding_model = embedded.model
        doc.processed_at = datetime.now(UTC)
        await session.commit()
    log.info(
        "knowledge document ready",
        extra={"document_id": str(document_id), "chunks": len(chunks), "tokens": embedded.tokens},
    )
    return "ready"


async def _fail(
    sessionmaker: async_sessionmaker[AsyncSession],
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    reason: str,
) -> str:
    async with sessionmaker() as session:
        await set_tenant(session, org_id=organization_id)
        doc = await session.get(KnowledgeDocument, document_id)
        if doc is not None and doc.deleted_at is None:
            doc.status, doc.error = "failed", reason[:500]
            doc.processed_at = datetime.now(UTC)
            await session.commit()
    log.warning(
        "knowledge document failed", extra={"document_id": str(document_id), "reason": reason}
    )
    return "failed"


# ---------- retrieval ----------


# Letters of the Indian scripts (Devanagari to Malayalam). The embedding model scores facts written
# in them low even for the right question, so a score below the cut-off says little about them.
INDIAN_SCRIPT = "[\u0900-\u0d7f]"
# So many of them are given to the agent without passing the cut-off, and more while they are short:
# measured with Telugu facts, the opening hours came last of eight for "when do you open?".
EXTRA_INDIAN, EXTRA_LETTERS = 4, 1500
MAX_INDIAN = 20


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    seq: int
    content: str
    score: float  # cosine similarity, 1 = identical
    indian: bool = False  # among the best facts in an Indian script: see `relevant`


async def retrieve(
    session: AsyncSession,
    embedder: EmbeddingProvider,
    *,
    organization_id: uuid.UUID,
    agent_id: uuid.UUID,
    queries: Sequence[str],
    k: int,
) -> list[RetrievedChunk]:
    """Top-k chunks of one agent's ready documents, best first. With several queries (the
    question as asked and its English words) the best score of a chunk counts. After them come
    more facts in an Indian script, if there are any. Tenant-filtered twice: the WHERE clause
    here and RLS (the session must carry `organization_id`)."""
    queries = list(dict.fromkeys(q for q in (raw.strip() for raw in queries) if q))
    if not queries:
        return []
    vectors = (await embedder.embed(queries)).vectors
    await set_tenant(session, org_id=organization_id)
    # pgvector >= 0.8: keep scanning the HNSW index until k rows pass the filters.
    await session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    base = (
        select(
            KnowledgeChunk.id,
            KnowledgeChunk.document_id,
            KnowledgeDocument.title,
            KnowledgeChunk.seq,
            KnowledgeChunk.content,
        )
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeChunk.agent_id == agent_id,
            KnowledgeChunk.embedding_model == embedder.model,
            KnowledgeDocument.deleted_at.is_(None),
            KnowledgeDocument.status == "ready",
        )
    )
    in_script = KnowledgeChunk.content.regexp_match(INDIAN_SCRIPT)
    best: dict[uuid.UUID, RetrievedChunk] = {}
    indian: dict[uuid.UUID, RetrievedChunk] = {}
    for vector in vectors:
        distance = KnowledgeChunk.embedding.cosine_distance(vector).label("distance")
        _keep_best(
            best,
            (await session.execute(base.add_columns(distance).order_by(distance).limit(k))).all(),
        )
        # `+ 0`: read this agent's chunks by the agent index. The vector index would search
        # everybody's chunks for a script that most agents don't have.
        exact = (distance.element + 0).label("distance")
        stmt = base.add_columns(exact).where(in_script).order_by(exact).limit(k + MAX_INDIAN)
        _keep_best(indian, (await session.execute(stmt)).all(), indian=True)
    # relaxed_order may return rows slightly out of order: sort exactly.
    top = sorted(best.values(), key=lambda c: -c.score)[:k]
    ids = {c.chunk_id for c in top}
    more = sorted((c for c in indian.values() if c.chunk_id not in ids), key=lambda c: -c.score)
    return [indian.get(c.chunk_id, c) for c in top] + _short_enough(more)


async def has_documents(
    session: AsyncSession, organization_id: uuid.UUID, agent_id: uuid.UUID
) -> bool:
    found = await session.scalar(
        select(KnowledgeDocument.id)
        .where(
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.agent_id == agent_id,
            KnowledgeDocument.deleted_at.is_(None),
            KnowledgeDocument.status == "ready",
        )
        .limit(1)
    )
    return found is not None


def _keep_best(
    found: dict[uuid.UUID, RetrievedChunk], rows: Sequence[Row[Any]], *, indian: bool = False
) -> None:
    for row in rows:
        score = round(1.0 - float(row.distance), 4)
        if row.id not in found or found[row.id].score < score:
            found[row.id] = RetrievedChunk(
                chunk_id=row.id,
                document_id=row.document_id,
                document_title=row.title,
                seq=row.seq,
                content=row.content,
                score=score,
                indian=indian,
            )


def _short_enough(chunks: Sequence[RetrievedChunk]) -> list[RetrievedChunk]:
    out: list[RetrievedChunk] = []
    letters = 0
    for c in chunks[:MAX_INDIAN]:
        letters += len(c.content)
        if len(out) >= EXTRA_INDIAN and letters > EXTRA_LETTERS:
            break
        out.append(c)
    return out


def relevant(chunks: Sequence[RetrievedChunk], min_score: float) -> list[RetrievedChunk]:
    """What the agent gets to read: chunks above the cut-off, then the best few in an Indian
    script that are below it."""
    good = [c for c in chunks if c.score >= min_score]
    return good + _short_enough([c for c in chunks if c.indian and c.score < min_score])
