from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, StringConstraints

from app.modules.organizations.schemas import OrgName


def _normalize(email: str) -> str:
    return email.strip().lower()


Email = Annotated[EmailStr, AfterValidator(_normalize)]
# Length is enforced by the password policy (core/security.py); this cap stops huge inputs
# reaching Argon2.
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Token = Annotated[str, StringConstraints(min_length=10, max_length=2048)]


class RegisterRequest(BaseModel):
    email: Email
    password: Password
    full_name: FullName
    # Left out by somebody who was invited to a team: they join that business instead.
    organization_name: OrgName | None = None
    invite_token: Token | None = None


class FirebaseSignIn(BaseModel):
    """A Firebase ID token, plus the sign-up details a new account needs (asked for only when
    the API answers `signup_details_needed`)."""

    id_token: Annotated[str, StringConstraints(min_length=20, max_length=4096)]
    full_name: FullName | None = None
    organization_name: OrgName | None = None
    invite_token: Token | None = None  # as in RegisterRequest
    # Only used when Firebase knows no email (phone sign-in).
    email: Email | None = None


class LoginRequest(BaseModel):
    email: Email
    password: Password


class AuthTokens(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class VerifyEmailRequest(BaseModel):
    token: Token


class ForgotPasswordRequest(BaseModel):
    email: Email


class ResetPasswordRequest(BaseModel):
    token: Token
    password: Password


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    email_verified: bool


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    organization_slug: str
    role: str


class MeResponse(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]
    # The vkata operator (PLATFORM_ADMIN_EMAILS): shows the Admin screens.
    platform_admin: bool = False
