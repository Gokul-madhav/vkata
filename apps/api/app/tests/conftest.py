"""Test fixtures. Tests run against real Postgres and Redis (docker compose `tools` service or
the CI service containers); only external vendors (S3, voice-engine HTTP) are mocked."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from moto import mock_aws
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.common.email import EmailMessage
from app.common.embeddings import FakeEmbeddings
from app.common.llm import FakeChat
from app.common.storage import ObjectStorage
from app.common.tasks import RecordingTaskQueue
from app.core.security import access_token, hash_password
from app.core.settings import ApiSettings
from app.database.models import Organization, OrganizationMember, User
from app.database.session import create_engine
from app.main import create_app
from app.modules.agent_builder.llm import FakeBuilder
from app.modules.assistant.llm import FakeAssistant
from app.modules.billing.service import create_subscription
from app.modules.knowledge.models import EMBEDDING_DIM
from app.modules.members.roles import Role

API_DIR = Path(__file__).resolve().parents[2]
VOICE_URL = "http://voice-engine.test"


OWNER_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://vkata:vkata@localhost:5432/vkata_test"
)
APP_URL = os.environ.get(
    "TEST_APP_DATABASE_URL", "postgresql+asyncpg://app_user:vkata_app@localhost:5432/vkata_test"
)


@pytest.fixture(scope="session")
def settings() -> ApiSettings:
    return ApiSettings(
        environment="test",
        database_url=APP_URL,  # the api runs as app_user, so RLS applies in tests too
        database_migration_url=OWNER_URL,
        # Own Redis DB: `clean` flushes it, which must not touch the worker tests' broker DB.
        redis_url=os.environ.get("TEST_API_REDIS_URL", "redis://localhost:6379/12"),
        voice_engine_internal_url=VOICE_URL,
        cors_origins="http://localhost:5173",
        cookie_secure=False,  # the test client talks plain http://test
        rate_login_ip="1000/60",
        rate_login_email="5/60",
        rate_signup_ip="1000/60",
        rate_reset_ip="1000/60",
        rate_reset_email="3/60",
        rate_resend_user="3/60",
        rate_test_chat_user="1000/60",
        rate_agent_builder_user="1000/60",
        embedding_provider="fake",
        s3_bucket="test-knowledge",
        s3_region="ap-south-1",
        s3_endpoint_url="",
        s3_access_key_id="test",
        s3_secret_access_key=SecretStr("test"),
        # Incoming calls free in tests by default; test_addons.py switches the add-on on.
        inbound_addon_required=False,
    )


@pytest.fixture(scope="session")
def migrated(settings: ApiSettings) -> None:
    """Bring the test database to the latest migration once per run (as the owner)."""
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.migration_url)
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
async def engine(settings: ApiSettings, migrated: None) -> AsyncIterator[AsyncEngine]:
    """Owner-role engine: DDL in tests, fixtures and cleanup. Bypasses RLS (table owner)."""
    eng = create_engine(settings.model_copy(update={"database_url": settings.migration_url}))
    yield eng
    await eng.dispose()


@pytest.fixture(scope="session")
async def app_engine(settings: ApiSettings, migrated: None) -> AsyncIterator[AsyncEngine]:
    """The api's own role (app_user): subject to Row Level Security."""
    eng = create_engine(settings)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """A session inside a transaction that is always rolled back: tests never leave data."""
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


VoiceHandler = Callable[[httpx.Request], httpx.Response]


def voice_ok(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/health":
        return httpx.Response(200, json={"status": "ok", "service": "voice-engine", "version": "t"})
    return httpx.Response(200, json={"status": "ok", "service": "voice-engine", "checks": []})


async def _client(app: FastAPI, voice: VoiceHandler) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        await app.state.http.aclose()
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(voice))
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


class MemoryEmailSender:
    """Test outbox. Collects messages instead of sending them."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> bool:
        self.sent.append(message)
        return True

    def link_token(self, to: str) -> str:
        """The token from the newest email to `to` (links carry it as `#token=`)."""
        for msg in reversed(self.sent):
            if msg.to == to:
                match = re.search(r"#token=([A-Za-z0-9._\-]+)", msg.text)
                assert match, msg.text
                return match.group(1)
        raise AssertionError(f"no email to {to}")


@pytest.fixture
def outbox() -> MemoryEmailSender:
    return MemoryEmailSender()


@pytest.fixture
def storage(settings: ApiSettings) -> Iterator[ObjectStorage]:
    """S3 is an external vendor: moto stands in for MinIO/S3."""
    with mock_aws():
        store = ObjectStorage.from_settings(settings)
        store.client.create_bucket(
            Bucket=settings.s3_bucket,
            CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
        )
        yield store


@pytest.fixture
def embedder() -> FakeEmbeddings:
    return FakeEmbeddings(EMBEDDING_DIM)


@pytest.fixture
def chat() -> FakeChat:
    return FakeChat()


@pytest.fixture
def builder() -> FakeBuilder:
    return FakeBuilder()


@pytest.fixture
def assistant() -> FakeAssistant:
    return FakeAssistant()


@pytest.fixture
def tasks() -> RecordingTaskQueue:
    return RecordingTaskQueue()


@pytest.fixture
def app(
    settings: ApiSettings,
    migrated: None,
    outbox: MemoryEmailSender,
    storage: ObjectStorage,
    embedder: FakeEmbeddings,
    chat: FakeChat,
    builder: FakeBuilder,
    assistant: FakeAssistant,
    tasks: RecordingTaskQueue,
) -> FastAPI:
    application = create_app(settings)
    application.state.email_sender = outbox
    application.state.storage = storage
    application.state.embedder = embedder
    application.state.chat_model = chat
    application.state.agent_builder = builder
    application.state.assistant = assistant
    application.state.task_queue = tasks
    return application


TABLES = (
    "inbound_routes, instant_routes, instant_leads, instant_setups, "
    "call_analytics_corrections, call_analytics, analysis_queue, test_numbers, "
    "call_transcript_segments, call_turn_metrics, usage_records, followup_tasks, "
    "recordings, call_webhook_events, "
    "call_slots, dispatch_registry, idempotency_keys, call_events, suppression_list, calls, "
    "campaign_contacts, campaigns, contact_consent_records, contact_tags, contacts, "
    "contact_imports, phone_numbers, org_compliance_profiles, "
    "knowledge_chunks, knowledge_documents, agent_versions, agents, audit_logs, invitations, "
    "organization_members, refresh_tokens, organizations, users"
)


@pytest.fixture
async def clean(engine: AsyncEngine, settings: ApiSettings) -> AsyncIterator[None]:
    """Empty auth tables and the rate-limit counters before a test (committed-data tests)."""
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    redis = Redis.from_url(settings.redis_url)
    await redis.flushdb()
    await redis.aclose()
    yield


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async for c in _client(app, voice_ok):
        yield c


@pytest.fixture
def make_client() -> Callable[[FastAPI, VoiceHandler], AsyncIterator[httpx.AsyncClient]]:
    """For tests that need a differently configured app or voice-engine behaviour."""
    return _client


PASSWORD = "Correct-horse-battery-9"


class Factory:
    """Creates users/orgs/memberships directly as the owner role and mints access tokens."""

    def __init__(self, engine: AsyncEngine, settings: ApiSettings) -> None:
        self.engine = engine
        self.settings = settings
        self._n = 0

    async def user(
        self, email: str | None = None, *, verified: bool = True, password: str = PASSWORD
    ) -> User:
        self._n += 1
        email = email or f"user{self._n}-{uuid.uuid4().hex[:6]}@example.com"
        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=f"User {self._n}",
            email_verified_at=datetime.now(UTC) if verified else None,
        )
        async with AsyncSession(self.engine, expire_on_commit=False) as s:
            s.add(user)
            await s.commit()
        return user

    async def org(self, owner: User, name: str = "Acme", plan: str = "growth") -> uuid.UUID:
        """An org with its owner, on `plan` (Phase 9; growth so older tests have room)."""
        org = Organization(name=name, slug=f"acme-{uuid.uuid4().hex[:8]}")
        async with AsyncSession(self.engine, expire_on_commit=False) as s:
            s.add(org)
            await s.flush()
            s.add(
                OrganizationMember(organization_id=org.id, user_id=owner.id, role=Role.OWNER.value)
            )
            await create_subscription(s, org.id, code=plan)
            await s.commit()
        return org.id

    async def member(self, org_id: uuid.UUID, user: User, role: Role) -> uuid.UUID:
        m = OrganizationMember(organization_id=org_id, user_id=user.id, role=role.value)
        async with AsyncSession(self.engine, expire_on_commit=False) as s:
            s.add(m)
            await s.commit()
        return m.id

    async def user_in(self, org_id: uuid.UUID, role: Role) -> tuple[User, uuid.UUID]:
        user = await self.user()
        return user, await self.member(org_id, user, role)

    def headers(self, user: User, org_id: uuid.UUID | None = None) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {access_token(self.settings, user.id, user.session_version)}"
        }
        if org_id is not None:
            h["X-Org-Id"] = str(org_id)
        return h


@pytest.fixture
def factory(engine: AsyncEngine, settings: ApiSettings, clean: None) -> Factory:
    return Factory(engine, settings)
