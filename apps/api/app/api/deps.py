"""Request dependencies: the session, the authenticated user, the org context and role checks.

The org is never taken from the client alone: `X-Org-Id` is only a *selector*. It is resolved
against the caller's membership; a non-member gets 404 (existence is not leaked), a member with
too low a role gets 403.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.email import EmailSender
from app.common.embeddings import EmbeddingProvider
from app.common.llm import ChatModel
from app.common.storage import ObjectStorage
from app.common.tasks import TaskQueue
from app.core.errors import AppError
from app.core.firebase import FirebaseVerifier
from app.core.security import decode_token
from app.core.settings import ApiSettings
from app.database.session import get_session
from app.database.tenant import set_tenant
from app.modules.auth.models import User
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.modules.telephony.base import DialRequest, TelephonyProvider
from app.modules.telephony.factory import create_provider

FAKE_EVENT = "telephony.fake_event"

_bearer = HTTPBearer(auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_settings_dep(request: Request) -> ApiSettings:
    settings: ApiSettings = request.app.state.settings
    return settings


def get_redis(request: Request) -> Redis:
    redis: Redis = request.app.state.redis
    return redis


def get_email_sender(request: Request) -> EmailSender:
    sender: EmailSender = request.app.state.email_sender
    return sender


def get_embedder(request: Request) -> EmbeddingProvider:
    embedder: EmbeddingProvider = request.app.state.embedder
    return embedder


def get_chat_model(request: Request) -> ChatModel:
    chat: ChatModel = request.app.state.chat_model
    return chat


def get_task_queue(request: Request) -> TaskQueue:
    tasks: TaskQueue = request.app.state.task_queue
    return tasks


def get_storage(request: Request) -> ObjectStorage:
    storage: ObjectStorage = request.app.state.storage
    return storage


def get_firebase(request: Request) -> FirebaseVerifier:
    verifier: FirebaseVerifier | None = getattr(request.app.state, "firebase", None)
    if verifier is None:
        raise AppError(
            "firebase_off",
            "Firebase sign-in is not set up on this server (FIREBASE_PROJECT_ID).",
            404,
        )
    return verifier


SettingsDep = Annotated[ApiSettings, Depends(get_settings_dep)]
RedisDep = Annotated[Redis, Depends(get_redis)]
EmailDep = Annotated[EmailSender, Depends(get_email_sender)]
EmbedderDep = Annotated[EmbeddingProvider, Depends(get_embedder)]
ChatDep = Annotated[ChatModel, Depends(get_chat_model)]
TasksDep = Annotated[TaskQueue, Depends(get_task_queue)]
StorageDep = Annotated[ObjectStorage, Depends(get_storage)]
FirebaseDep = Annotated[FirebaseVerifier, Depends(get_firebase)]


def get_telephony(request: Request) -> TelephonyProvider:
    """Created on first use (a Plivo misconfiguration must not stop the api from starting).
    Tests put a FakeProvider in app.state.telephony."""
    provider = getattr(request.app.state, "telephony", None)
    if provider is None:
        settings: ApiSettings = request.app.state.settings
        tasks: TaskQueue = request.app.state.task_queue

        def on_fake_dial(req: DialRequest) -> None:
            tasks.enqueue(FAKE_EVENT, str(req.organization_id), str(req.call_id), "0")

        provider = create_provider(settings, on_fake_dial=on_fake_dial)
        request.app.state.telephony = provider
    return provider


TelephonyDep = Annotated[TelephonyProvider, Depends(get_telephony)]


def get_outbound_http(request: Request) -> httpx.AsyncClient:
    """Client for calls to the outside world (Google OAuth/Sheets, test webhooks): no
    redirects followed, the webhook timeout. Tests put a MockTransport client here."""
    client: httpx.AsyncClient | None = getattr(request.app.state, "outbound_http", None)
    if client is None:
        settings: ApiSettings = request.app.state.settings
        client = httpx.AsyncClient(timeout=settings.webhook_timeout_s, follow_redirects=False)
        request.app.state.outbound_http = client
    return client


OutboundHttpDep = Annotated[httpx.AsyncClient, Depends(get_outbound_http)]


async def current_user(
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AppError(
            "not_authenticated", "Not authenticated", 401, headers={"WWW-Authenticate": "Bearer"}
        )
    claims = decode_token(settings, "access", creds.credentials)
    user = await session.get(User, claims.user_id)
    # A password reset bumps session_version, which kills every earlier access token.
    if user is None or not user.is_active or claims.raw.get("sv") != user.session_version:
        raise AppError(
            "invalid_token", "Not authenticated", 401, headers={"WWW-Authenticate": "Bearer"}
        )
    await set_tenant(session, user_id=user.id)
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@dataclass(frozen=True)
class OrgContext:
    user: User
    organization_id: uuid.UUID
    member_id: uuid.UUID
    role: Role


def org_not_found() -> AppError:
    return AppError("org_not_found", "Organization not found", 404)


async def org_context(
    user: CurrentUser,
    session: SessionDep,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> OrgContext:
    if not x_org_id:
        raise AppError("org_required", "Select an organization (X-Org-Id header)", 400)
    try:
        org_id = uuid.UUID(x_org_id)
    except ValueError as e:
        raise org_not_found() from e
    member = (
        await session.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise org_not_found()
    await set_tenant(session, org_id=org_id)
    return OrgContext(
        user=user, organization_id=org_id, member_id=member.id, role=Role(member.role)
    )


def require_role(minimum: Role) -> Callable[..., Awaitable[OrgContext]]:
    """`ctx: Annotated[OrgContext, Depends(require_role(Role.ADMIN))]`."""

    async def check(ctx: Annotated[OrgContext, Depends(org_context)]) -> OrgContext:
        if not ctx.role.at_least(minimum):
            raise AppError(
                "insufficient_role", f"This action needs the {minimum.value} role or higher", 403
            )
        return ctx

    check.__name__ = f"require_{minimum.value}"
    return check


Viewer = Annotated[OrgContext, Depends(require_role(Role.VIEWER))]
Manager = Annotated[OrgContext, Depends(require_role(Role.MANAGER))]
Admin = Annotated[OrgContext, Depends(require_role(Role.ADMIN))]
Owner = Annotated[OrgContext, Depends(require_role(Role.OWNER))]


def is_platform_admin(settings: ApiSettings, user: User) -> bool:
    """A platform admin: email on PLATFORM_ADMIN_EMAILS **and** confirmed (otherwise anyone
    could sign up with that address before the operator does)."""
    return user.email_verified_at is not None and user.email.lower() in settings.platform_admin_set


async def platform_admin(user: CurrentUser, settings: SettingsDep) -> User:
    if not is_platform_admin(settings, user):
        raise AppError("not_found", "Not found", 404)  # the admin area is not advertised
    return user


PlatformAdmin = Annotated[User, Depends(platform_admin)]
