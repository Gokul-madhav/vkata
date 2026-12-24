"""Knowledge base: upload validation, extraction, chunking, processing paths and retrieval
isolation between organizations."""

from __future__ import annotations

import io
import itertools
import uuid
import zipfile
from typing import Any

import docx
import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.common.embeddings import EmbeddingError, Embeddings, FakeEmbeddings
from app.common.storage import ObjectStorage
from app.common.tasks import PROCESS_DOCUMENT, RecordingTaskQueue
from app.core.settings import ApiSettings
from app.database.session import create_sessionmaker
from app.database.tenant import set_tenant
from app.modules.knowledge.extraction import (
    DOCX,
    PDF,
    TXT,
    ExtractionError,
    RejectedFile,
    chunk_text,
    extract_text,
    normalize,
    safe_filename,
    sniff,
)
from app.modules.knowledge.models import KnowledgeChunk
from app.modules.knowledge.service import RetrievedChunk, process_document, relevant, retrieve
from app.modules.members.roles import Role
from app.tests.conftest import Factory

pytestmark = pytest.mark.usefixtures("clean")


def make_pdf(text_lines: list[str]) -> bytes:
    """A small valid PDF with real text (Helvetica, one page), built by hand."""
    stream = (
        "BT /F1 12 Tf 72 720 Td 14 TL "
        + " ".join(f"({line.replace('(', '').replace(')', '')}) '" for line in text_lines)
        + " ET"
    )
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def make_docx(paragraphs: list[str]) -> bytes:
    document = docx.Document()
    for p in paragraphs:
        document.add_paragraph(p)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "2BHK"
    table.rows[0].cells[1].text = "80 lakh"
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


# ---------- pure functions ----------


def test_sniff_checks_content_not_names() -> None:
    assert sniff(make_pdf(["hello"]), "a.pdf") == PDF
    assert sniff(make_docx(["hello"]), "a.docx") == DOCX
    assert sniff("నమస్కారం".encode(), "notes.txt") == TXT
    assert sniff(b"# Title", "faq.md") == TXT
    with pytest.raises(RejectedFile, match="Only PDF"):
        sniff(b"hello", "run.exe")
    with pytest.raises(RejectedFile, match="doesn't match"):
        sniff(b"just text", "fake.pdf")
    with pytest.raises(RejectedFile, match="not a readable"):
        sniff(b"\x00\x01binary", "a.txt")
    with pytest.raises(RejectedFile, match="damaged"):
        sniff(b"PK\x03\x04garbage", "a.docx")
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(RejectedFile, match="not a Word document"):
        sniff(zbuf.getvalue(), "a.docx")


def test_extracts_pdf_docx_and_text() -> None:
    limits: dict[str, Any] = {"max_pages": 10, "max_chars": 10_000}
    assert "Kokapet" in extract_text(make_pdf(["Flats in Kokapet", "From 20 lakh"]), PDF, **limits)
    out = extract_text(make_docx(["Sunrise Homes", "Site visits daily"]), DOCX, **limits)
    assert "Site visits daily" in out and "2BHK | 80 lakh" in out
    with pytest.raises(ExtractionError, match="couldn't be read"):
        extract_text(b"%PDF-1.4 broken", PDF, **limits)
    with pytest.raises(ExtractionError, match="No text"):
        extract_text(b"   \n\n ", TXT, **limits)
    with pytest.raises(ExtractionError, match="more than"):
        extract_text(b"x" * 200, TXT, max_pages=10, max_chars=100)


def test_normalize_and_safe_filename() -> None:
    assert normalize("a\u00a0 b\r\n\r\n\r\n\r\nc\x07") == "a b\n\nc"
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("C:\\Users\\me\\Price list (v2).pdf") == "Price list _v2_.pdf"


def test_chunking_respects_size_and_overlaps() -> None:
    sentences = [f"Sentence number {i} is about flats." for i in range(60)]
    text = " ".join(sentences)
    chunks = chunk_text(text, size=300, overlap=80)
    assert len(chunks) > 3
    assert all(len(c.content) <= 300 for c in chunks)
    assert [c.seq for c in chunks] == list(range(len(chunks)))
    # Consecutive chunks share text (the overlap), and nothing is lost.
    for prev, nxt in itertools.pairwise(chunks):
        carried = nxt.content.split("\n")[0]
        assert carried in prev.content.split("\n")[-3:]
    joined = "\n".join(c.content for c in chunks)
    assert all(s in joined for s in sentences)
    assert chunk_text(text, size=300, overlap=80) == chunks  # deterministic
    hard = chunk_text("x" * 1000, size=300, overlap=50)
    assert all(len(c.content) <= 300 for c in hard)


# ---------- API ----------


async def agent_for(
    client: httpx.AsyncClient, factory: Factory
) -> tuple[dict[str, str], uuid.UUID, str]:
    user = await factory.user()
    org = await factory.org(user)
    h = factory.headers(user, org)
    r = await client.post("/api/v1/agents", json={"name": "Asha"}, headers=h)
    return h, org, r.json()["id"]


async def upload(
    client: httpx.AsyncClient, h: dict[str, str], agent_id: str, name: str, data: bytes
) -> httpx.Response:
    return await client.post(
        f"/api/v1/agents/{agent_id}/knowledge/uploads", files={"file": (name, data)}, headers=h
    )


async def test_upload_validation(
    client: httpx.AsyncClient, factory: Factory, settings: ApiSettings
) -> None:
    h, _, agent = await agent_for(client, factory)
    cases = [
        ("a.exe", b"MZ\x90\x00", 415),
        ("price.pdf", b"not a pdf", 415),
        ("empty.txt", b"", 422),
        ("big.txt", b"a" * (settings.knowledge_max_upload_mb * 1024 * 1024 + 1), 413),
    ]
    for name, data, status in cases:
        r = await upload(client, h, agent, name, data)
        assert r.status_code == status, (name, r.text)
    ok = await upload(client, h, agent, "faq.txt", b"Site visits run every day.")
    assert ok.status_code == 201
    dup = await upload(client, h, agent, "copy.txt", b"Site visits run every day.")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_document"


async def test_upload_stores_file_and_enqueues(
    client: httpx.AsyncClient, factory: Factory, storage: ObjectStorage, tasks: RecordingTaskQueue
) -> None:
    h, org, agent = await agent_for(client, factory)
    r = await upload(client, h, agent, "Price list.pdf", make_pdf(["2BHK from 80 lakh"]))
    doc = r.json()
    assert doc["status"] == "uploaded" and doc["mime"] == PDF and doc["title"] == "Price list.pdf"
    assert tasks.sent == [(PROCESS_DOCUMENT, (str(org), doc["id"]))]
    key = f"orgs/{org}/agents/{agent}/knowledge/{doc['id']}/Price list.pdf"
    assert storage.exists(key)

    viewer, _ = await factory.user_in(org, Role.VIEWER)
    hv = factory.headers(viewer, org)
    assert (await client.get(f"/api/v1/agents/{agent}/knowledge", headers=hv)).json()["items"][0][
        "id"
    ] == doc["id"]
    assert (await upload(client, hv, agent, "x.txt", b"x")).status_code == 403


async def _process(
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: Any,
    settings: ApiSettings,
    org: uuid.UUID,
    doc_id: str,
) -> str:
    return await process_document(
        create_sessionmaker(app_engine),
        storage,
        embedder,
        settings,
        organization_id=org,
        document_id=uuid.UUID(doc_id),
    )


async def test_processing_success_then_search(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
) -> None:
    h, org, agent = await agent_for(client, factory)
    small = settings.model_copy(
        update={"knowledge_chunk_chars": 200, "knowledge_chunk_overlap": 40}
    )
    paragraphs = [f"Tower {i} has a gym, a pool and parking for {i} cars." for i in range(20)]
    doc = (await upload(client, h, agent, "towers.docx", make_docx(paragraphs))).json()

    assert await _process(app_engine, storage, embedder, small, org, doc["id"]) == "ready"
    got = (await client.get(f"/api/v1/agents/{agent}/knowledge/{doc['id']}", headers=h)).json()
    assert got["status"] == "ready" and got["chunk_count"] > 1 and got["error"] is None

    # A redelivered task replaces the chunks instead of duplicating them.
    assert await _process(app_engine, storage, embedder, small, org, doc["id"]) == "ready"
    async with create_sessionmaker(app_engine)() as s:
        await set_tenant(s, org_id=org)
        n = (await s.execute(select(func.count()).select_from(KnowledgeChunk))).scalar_one()
    assert n == got["chunk_count"]

    faq = await client.post(
        f"/api/v1/agents/{agent}/knowledge/faqs",
        json={"question": "Is there a swimming pool?", "answer": "Yes, an Olympic swimming pool."},
        headers=h,
    )
    assert await _process(app_engine, storage, embedder, small, org, faq.json()["id"]) == "ready"
    hits = (
        await client.post(
            f"/api/v1/agents/{agent}/knowledge/search",
            json={"query": "olympic swimming pool", "k": 3},
            headers=h,
        )
    ).json()["items"]
    assert hits[0]["document_id"] == faq.json()["id"]
    assert hits[0]["score"] >= hits[-1]["score"]

    # Deleting a document removes it from retrieval at once.
    assert (
        await client.delete(f"/api/v1/agents/{agent}/knowledge/{faq.json()['id']}", headers=h)
    ).status_code == 204
    hits = (
        await client.post(
            f"/api/v1/agents/{agent}/knowledge/search",
            json={"query": "olympic swimming pool"},
            headers=h,
        )
    ).json()["items"]
    assert all(hit["document_id"] != faq.json()["id"] for hit in hits)


class FailingEmbeddings(FakeEmbeddings):
    async def embed(self, texts: Any) -> Embeddings:
        raise EmbeddingError("the embedding provider rejected the API key")


async def test_processing_failure_paths(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
    tasks: RecordingTaskQueue,
) -> None:
    h, org, agent = await agent_for(client, factory)
    # A PDF that passes the sniff but has no text layer (like a scan).
    scanned = (await upload(client, h, agent, "scan.pdf", make_pdf([]))).json()
    assert await _process(app_engine, storage, embedder, settings, org, scanned["id"]) == "failed"
    got = (await client.get(f"/api/v1/agents/{agent}/knowledge/{scanned['id']}", headers=h)).json()
    assert got["status"] == "failed" and "OCR" in got["error"]

    text_doc = (await upload(client, h, agent, "a.txt", b"Parking is free.")).json()
    failing = FailingEmbeddings(1536)
    assert await _process(app_engine, storage, failing, settings, org, text_doc["id"]) == "failed"
    got = (await client.get(f"/api/v1/agents/{agent}/knowledge/{text_doc['id']}", headers=h)).json()
    assert got["error"] == "the embedding provider rejected the API key"

    # Reprocess puts it back in the queue; then it succeeds.
    r = await client.post(f"/api/v1/agents/{agent}/knowledge/{text_doc['id']}/reprocess", headers=h)
    assert r.json()["status"] == "uploaded" and tasks.sent[-1][1][1] == text_doc["id"]
    assert await _process(app_engine, storage, embedder, settings, org, text_doc["id"]) == "ready"

    # A document deleted before the worker gets to it is skipped.
    gone = (await upload(client, h, agent, "b.txt", b"Gone soon.")).json()
    await client.delete(f"/api/v1/agents/{agent}/knowledge/{gone['id']}", headers=h)
    assert await _process(app_engine, storage, embedder, settings, org, gone["id"]) == "skipped"
    # Unknown document id under the right org: skipped, nothing raised.
    assert (
        await _process(app_engine, storage, embedder, settings, org, str(uuid.uuid4())) == "skipped"
    )


async def test_a_question_finds_facts_in_english_and_in_indian_scripts(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
) -> None:
    h, org, agent = await agent_for(client, factory)
    h_b, org_b, agent_b = await agent_for(client, factory)
    english = "Teeth cleaning price: 800 rupees."
    long = "- " * 300  # the facts are long, so only the best four come along
    telugu = [
        f"{n}: 9 - 6 {long}".strip() for n in ("సోమవారం", "మంగళవారం", "బుధవారం", "గురువారం", "శుక్రవారం")
    ]
    for i, fact in enumerate([english, "Parking is behind the building.", *telugu]):
        doc = (await upload(client, h, agent, f"{i}.txt", fact.encode())).json()
        assert await _process(app_engine, storage, embedder, settings, org, doc["id"]) == "ready"
    other = (await upload(client, h_b, agent_b, "o.txt", "ఇతరుల సమాచారం".encode())).json()
    assert await _process(app_engine, storage, embedder, settings, org_b, other["id"]) == "ready"

    async def ask(*queries: str, k: int = 1) -> list[RetrievedChunk]:
        async with create_sessionmaker(app_engine)() as s:
            return await retrieve(
                s,
                embedder,
                organization_id=org,
                agent_id=uuid.UUID(agent),
                queries=queries,
                k=k,
            )

    def ours(c: RetrievedChunk) -> bool:
        return any(t.startswith(c.content.strip()) for t in telugu)

    # The question as asked shares no word with the English fact; its English words find it. Both
    # are embedded in one request.
    before = embedder.calls
    hits = await ask("dental hygiene charges", "teeth cleaning price")
    assert embedder.calls == before + 1
    assert hits[0].content == english and hits[0].score > 0.5 and not hits[0].indian

    # Facts in an Indian script come along although they score below the cut-off: four at most,
    # and never those of another business.
    kept = relevant(hits, 0.2)
    assert kept[0].content == english
    assert len(kept) == 5 and all(c.indian and ours(c) for c in kept[1:])
    # Also when they already fill the normal places.
    kept = relevant(await ask("xyz", k=8), 0.2)
    assert len(kept) == 4 and all(ours(c) for c in kept)

    # Short facts cost little: all of them come along.
    h_d, org_d, agent_d = await agent_for(client, factory)
    for i in range(7):
        doc = (
            await upload(client, h_d, agent_d, f"{i}.txt", f"{'అ' * (i + 1)}: 9".encode())
        ).json()
        assert await _process(app_engine, storage, embedder, settings, org_d, doc["id"]) == "ready"
    async with create_sessionmaker(app_engine)() as s:
        hits = await retrieve(
            s,
            embedder,
            organization_id=org_d,
            agent_id=uuid.UUID(agent_d),
            queries=["when do you open"],
            k=1,
        )
    assert len(relevant(hits, 0.2)) == 7

    # No such facts: nothing changes.
    h_c, org_c, agent_c = await agent_for(client, factory)
    doc = (await upload(client, h_c, agent_c, "c.txt", english.encode())).json()
    assert await _process(app_engine, storage, embedder, settings, org_c, doc["id"]) == "ready"
    async with create_sessionmaker(app_engine)() as s:
        hits = await retrieve(
            s,
            embedder,
            organization_id=org_c,
            agent_id=uuid.UUID(agent_c),
            queries=["ఎంత?", " ", "ఎంత?"],
            k=4,
        )
    assert [c.indian for c in hits] == [False] and relevant(hits, 0.2) == []


async def test_retrieval_never_crosses_organizations(
    client: httpx.AsyncClient,
    factory: Factory,
    app_engine: AsyncEngine,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    settings: ApiSettings,
) -> None:
    h_a, org_a, agent_a = await agent_for(client, factory)
    h_b, org_b, agent_b = await agent_for(client, factory)
    same = b"The clubhouse opens at six in the morning."
    doc_a = (await upload(client, h_a, agent_a, "a.txt", same)).json()
    doc_b = (await upload(client, h_b, agent_b, "b.txt", same)).json()
    for org, doc in ((org_a, doc_a), (org_b, doc_b)):
        assert await _process(app_engine, storage, embedder, settings, org, doc["id"]) == "ready"

    maker = create_sessionmaker(app_engine)
    async with maker() as s:
        hits = await retrieve(
            s,
            embedder,
            organization_id=org_a,
            agent_id=uuid.UUID(agent_a),
            queries=["clubhouse"],
            k=10,
        )
    assert {h.document_id for h in hits} == {uuid.UUID(doc_a["id"])}
    # Org A's context asking for org B's agent gets nothing (WHERE clause and RLS).
    async with maker() as s:
        hits = await retrieve(
            s,
            embedder,
            organization_id=org_a,
            agent_id=uuid.UUID(agent_b),
            queries=["clubhouse"],
            k=10,
        )
    assert hits == []
    # Raw SQL as the app role without any org context sees no chunks at all.
    async with app_engine.connect() as conn:
        for table in ("knowledge_chunks", "knowledge_documents", "agents", "agent_versions"):
            assert (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one() == 0  # noqa: S608
    # Through the API, B can't search A's agent.
    r = await client.post(
        f"/api/v1/agents/{agent_a}/knowledge/search", json={"query": "clubhouse"}, headers=h_b
    )
    assert r.status_code == 404
