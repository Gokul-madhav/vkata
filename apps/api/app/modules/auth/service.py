"""Refresh-token rotation with reuse detection, and the email-link flows."""

from __future__ import annotations

import hmac
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.email import EmailMessage, EmailSender
from app.core.errors import AppError
from app.core.security import encode_token, fingerprint, new_token, token_hash
from app.core.settings import ApiSettings
from app.modules.audit import service as audit
from app.modules.audit.actions import REFRESH_REUSE
from app.modules.auth.models import RefreshToken, User


def now() -> datetime:
    return datetime.now(UTC)


def _session_expired() -> AppError:
    return AppError("session_expired", "Your session has ended. Please sign in again.", 401)


async def issue_refresh_token(
    session: AsyncSession,
    settings: ApiSettings,
    user_id: uuid.UUID,
    family_id: uuid.UUID | None = None,
) -> str:
    token, digest = new_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id or uuid.uuid4(),
            token_hash=digest,
            expires_at=now() + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    await session.flush()
    return token


async def revoke_family(session: AsyncSession, family_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now())
    )


async def revoke_all_for_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now())
    )


async def rotate_refresh_token(
    session: AsyncSession, settings: ApiSettings, raw: str, request: Request
) -> tuple[User, str]:
    """Consume `raw` and return (user, new token in the same family).

    A token that was already used means it was copied: the whole family is revoked, so both
    the attacker and the victim must sign in again. The row lock serialises concurrent refreshes.
    """
    row = (
        await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash(raw)).with_for_update()
        )
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        raise _session_expired()
    if row.used_at is not None:
        await revoke_family(session, row.family_id)
        audit.record(
            session,
            action=REFRESH_REUSE,
            entity_type="user",
            entity_id=row.user_id,
            actor_user_id=row.user_id,
            request=request,
        )
        await session.commit()
        raise _session_expired()
    if row.expires_at <= now():
        raise _session_expired()
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise _session_expired()
    row.used_at = now()
    new = await issue_refresh_token(session, settings, user.id, row.family_id)
    await session.commit()
    return user, new


# ---- email links ----


def _verify_fp(settings: ApiSettings, user: User) -> str:
    return fingerprint(settings, f"verify|{user.email}")


def _reset_fp(settings: ApiSettings, user: User) -> str:
    return fingerprint(settings, f"reset|{user.password_hash}")


async def send_verification_email(settings: ApiSettings, sender: EmailSender, user: User) -> None:
    token = encode_token(
        settings,
        "verify_email",
        user.id,
        timedelta(hours=settings.email_verify_ttl_h),
        {"fp": _verify_fp(settings, user)},
    )
    link = f"{settings.web_base_url}/verify-email#token={token}"
    await sender.send(
        EmailMessage(
            to=user.email,
            subject="Confirm your email address",
            text=(
                f"Hi {user.full_name},\n\nConfirm your email address:\n{link}\n\n"
                f"The link works for {settings.email_verify_ttl_h} hours. "
                "Sign in to Vakta first if you are asked to. "
                "If you didn't create an account, ignore this email and don't open the link."
            ),
        )
    )


async def send_reset_email(settings: ApiSettings, sender: EmailSender, user: User) -> None:
    token = encode_token(
        settings,
        "reset_password",
        user.id,
        timedelta(minutes=settings.password_reset_ttl_min),
        {"fp": _reset_fp(settings, user)},
    )
    link = f"{settings.web_base_url}/reset-password#token={token}"
    await sender.send(
        EmailMessage(
            to=user.email,
            subject="Reset your password",
            text=(
                f"Hi {user.full_name},\n\nReset your password:\n{link}\n\n"
                f"The link works once, for {settings.password_reset_ttl_min} minutes. "
                "If you didn't ask for this, ignore this email; your password is unchanged."
            ),
        )
    )


def verify_fp_matches(settings: ApiSettings, user: User, fp: object) -> bool:
    return isinstance(fp, str) and hmac.compare_digest(fp, _verify_fp(settings, user))


def reset_fp_matches(settings: ApiSettings, user: User, fp: object) -> bool:
    return isinstance(fp, str) and hmac.compare_digest(fp, _reset_fp(settings, user))
