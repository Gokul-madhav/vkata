from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.modules.auth.schemas import Email, Token
from app.modules.members.roles import Role


class MemberOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    joined_at: datetime


class MemberRoleUpdate(BaseModel):
    role: Role


class InvitationCreate(BaseModel):
    email: Email
    role: Role = Role.VIEWER


InvitationStatus = Literal["pending", "expired", "accepted", "revoked"]


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    status: InvitationStatus
    expires_at: datetime
    created_at: datetime
    invited_by_user_id: uuid.UUID | None


class InvitationToken(BaseModel):
    token: Token


class InvitationPreview(BaseModel):
    organization_name: str
    email: str
    role: Role
    status: InvitationStatus
    expires_at: datetime
