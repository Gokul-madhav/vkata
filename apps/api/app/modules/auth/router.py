"""/api/v1/auth: register, login, refresh, logout, email verification, password reset, me."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, EmailDep, RedisDep, SessionDep, SettingsDep
from app.common import rate_limit
from app.common.rate_limit import Limit
from app.core.errors import AppError, error_body
from app.core.security import (
    access_token,
    check_password,
    decode_token,
    hash_password,
    needs_rehash,
    token_hash,
    verify_password,
)
from app.core.settings import ApiSettings
from app.modules.audit import service as audit
from app.modules.audit.actions import (
    EMAIL_VERIFIED,
    LOGGED_IN,
    LOGGED_OUT,
    LOGIN_FAILED,
    PASSWORD_RESET,
    REGISTERED,
)
from app.modules.auth import service
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.schemas import (
    AuthTokens,
    ForgotPasswordRequest,
    LoginRequest,
    MembershipOut,
    MeResponse,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
    VerifyEmailRequest,
)
from app.modules.members.models import OrganizationMember
from app.modules.organizations.models import Organization
from app.modules.organizations.service import create_organization

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_PATH = "/api/v1/auth"


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _set_refresh_cookie(response: Response, settings: ApiSettings, token: str) -> None:
    response.set_cookie(
        settings.refresh_cookie_name,
        token,
        max_age=int(timedelta(days=settings.refresh_token_ttl_days).total_seconds()),
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response, settings: ApiSettings) -> None:
    response.delete_cookie(
        settings.refresh_cookie_name,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _tokens(settings: ApiSettings, user: User) -> AuthTokens:
    token = access_token(settings, user.id, user.session_version)
    return AuthTokens(access_token=token, expires_in=settings.access_token_ttl_s)


def _refresh_cookie(request: Request, settings: ApiSettings) -> str | None:
    return request.cookies.get(settings.refresh_cookie_name)


@router.post("/register", response_model=AuthTokens, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    email_sender: EmailDep,
) -> AuthTokens:
    await rate_limit.hit(redis, Limit.parse("signup_ip", settings.rate_signup_ip), _ip(request))
    check_password(body.password, body.email)
    exists = await session.scalar(select(User.id).where(User.email == body.email))
    if exists is not None:
        raise AppError("email_taken", "An account with this email already exists", 409)
    user = User(
        email=body.email, password_hash=hash_password(body.password), full_name=body.full_name
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as e:  # concurrent signup with the same email
        raise AppError("email_taken", "An account with this email already exists", 409) from e
    org, _ = await create_organization(
        session, owner=user, name=body.organization_name, request=request
    )
    audit.record(
        session,
        action=REGISTERED,
        entity_type="user",
        entity_id=user.id,
        organization_id=org.id,
        actor_user_id=user.id,
        request=request,
    )
    refresh = await service.issue_refresh_token(session, settings, user.id)
    await session.commit()
    await service.send_verification_email(settings, email_sender, user)
    _set_refresh_cookie(response, settings, refresh)
    return _tokens(settings, user)


@router.post("/login", response_model=AuthTokens)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
) -> AuthTokens:
    await rate_limit.hit(redis, Limit.parse("login_ip", settings.rate_login_ip), _ip(request))
    email_limit = Limit.parse("login_email", settings.rate_login_email)
    await rate_limit.hit(redis, email_limit, body.email)

    user = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else None, body.password)
    if user is None or not ok or not user.is_active:
        if user is not None:
            audit.record(
                session, action=LOGIN_FAILED, entity_type="user", entity_id=user.id,
                actor_user_id=user.id, request=request,
            )  # fmt: skip
            await session.commit()
        raise AppError("invalid_credentials", "Email or password is incorrect", 401)

    await rate_limit.reset(redis, email_limit, body.email)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = service.now()
    audit.record(
        session, action=LOGGED_IN, entity_type="user", entity_id=user.id,
        actor_user_id=user.id, request=request,
    )  # fmt: skip
    refresh = await service.issue_refresh_token(session, settings, user.id)
    await session.commit()
    _set_refresh_cookie(response, settings, refresh)
    return _tokens(settings, user)


@router.post("/refresh", response_model=AuthTokens)
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> AuthTokens | JSONResponse:
    raw = _refresh_cookie(request, settings)
    if not raw:
        raise AppError("session_expired", "Your session has ended. Please sign in again.", 401)
    try:
        user, new = await service.rotate_refresh_token(session, settings, raw, request)
    except AppError as e:
        # Return (not raise) so the cookie-clearing header survives on the error response.
        failed = JSONResponse(error_body(e.code, e.message), e.status_code)
        _clear_refresh_cookie(failed, settings)
        return failed
    _set_refresh_cookie(response, settings, new)
    return _tokens(settings, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, session: SessionDep, settings: SettingsDep) -> Response:
    """Revokes the whole refresh-token family of this browser. Works with an expired access
    token, so a user can always sign out."""
    raw = _refresh_cookie(request, settings)
    if raw:
        row = (
            await session.execute(
                select(RefreshToken).where(RefreshToken.token_hash == token_hash(raw))
            )
        ).scalar_one_or_none()
        if row is not None:
            await service.revoke_family(session, row.family_id)
            audit.record(
                session, action=LOGGED_OUT, entity_type="user", entity_id=row.user_id,
                actor_user_id=row.user_id, request=request,
            )  # fmt: skip
            await session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(response, settings)
    return response


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
async def verify_email(
    body: VerifyEmailRequest, request: Request, session: SessionDep, settings: SettingsDep
) -> None:
    claims = decode_token(settings, "verify_email", body.token)
    user = await session.get(User, claims.user_id)
    if user is None:
        raise AppError("invalid_or_expired_link", "This link is invalid or expired", 400)
    if user.email_verified_at is not None:
        return  # already verified: clicking the link twice is harmless
    if not service.verify_fp_matches(settings, user, claims.raw.get("fp")):
        raise AppError("invalid_or_expired_link", "This link is invalid or expired", 400)
    user.email_verified_at = service.now()
    audit.record(
        session, action=EMAIL_VERIFIED, entity_type="user", entity_id=user.id,
        actor_user_id=user.id, request=request,
    )  # fmt: skip
    await session.commit()


@router.post("/resend-verification", status_code=status.HTTP_204_NO_CONTENT)
async def resend_verification(
    user: CurrentUser, settings: SettingsDep, redis: RedisDep, email_sender: EmailDep
) -> None:
    if user.email_verified_at is not None:
        return
    await rate_limit.hit(redis, Limit.parse("resend_user", settings.rate_resend_user), str(user.id))
    await service.send_verification_email(settings, email_sender, user)


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
async def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
    email_sender: EmailDep,
) -> None:
    """Always 204, whether or not the account exists (no account enumeration)."""
    await rate_limit.hit(redis, Limit.parse("reset_ip", settings.rate_reset_ip), _ip(request))
    await rate_limit.hit(redis, Limit.parse("reset_email", settings.rate_reset_email), body.email)
    user = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    if user is not None and user.is_active:
        await service.send_reset_email(settings, email_sender, user)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    redis: RedisDep,
) -> None:
    await rate_limit.hit(redis, Limit.parse("reset_ip", settings.rate_reset_ip), _ip(request))
    claims = decode_token(settings, "reset_password", body.token)
    user = await session.get(User, claims.user_id)
    if (
        user is None
        or not user.is_active
        or not service.reset_fp_matches(settings, user, claims.raw.get("fp"))
    ):
        raise AppError("invalid_or_expired_link", "This link is invalid or expired", 400)
    check_password(body.password, user.email)
    user.password_hash = hash_password(body.password)
    user.password_changed_at = service.now()
    user.session_version += 1
    # A reset proves control of the inbox.
    user.email_verified_at = user.email_verified_at or service.now()
    await service.revoke_all_for_user(session, user.id)  # sign out every device
    audit.record(
        session, action=PASSWORD_RESET, entity_type="user", entity_id=user.id,
        actor_user_id=user.id, request=request,
    )  # fmt: skip
    await session.commit()


@router.get("/me", response_model=MeResponse)
async def me(user: CurrentUser, session: SessionDep) -> MeResponse:
    rows = (
        await session.execute(
            select(OrganizationMember.role, Organization)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id == user.id)
            .order_by(Organization.name, Organization.id)
        )
    ).all()
    return MeResponse(
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            email_verified=user.email_verified_at is not None,
        ),
        memberships=[
            MembershipOut(
                organization_id=org.id,
                organization_name=org.name,
                organization_slug=org.slug,
                role=role,
            )
            for role, org in rows
        ],
    )
