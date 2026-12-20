from __future__ import annotations

import re
import secrets
import unicodedata
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.tenant import set_tenant
from app.modules.audit import service as audit
from app.modules.audit.actions import ORG_CREATED
from app.modules.auth.models import User
from app.modules.billing.service import create_subscription
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization


def make_slug(name: str) -> str:
    """ASCII slug + random suffix (unique without a lookup; names need not be unique)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60] or "org"
    return f"{base}-{secrets.token_hex(3)}"


async def create_organization(
    session: AsyncSession,
    *,
    owner: User,
    name: str,
    timezone: str = "Asia/Kolkata",
    request: Request | None = None,
) -> tuple[Organization, OrganizationMember]:
    """Creates the org and makes `owner` its owner. Caller commits."""
    org = Organization(name=name, slug=make_slug(name), timezone=timezone)
    session.add(org)
    await session.flush()
    # The membership insert is checked by RLS against the org context.
    await set_tenant(session, org_id=org.id, user_id=owner.id)
    member = OrganizationMember(organization_id=org.id, user_id=owner.id, role=Role.OWNER.value)
    session.add(member)
    await session.flush()
    # Every business starts on the free plan; its free credits come once per user. The row
    # lock keeps two businesses made at the same moment from both getting them.
    await session.refresh(owner, with_for_update=True)
    first = owner.free_trial_used_at is None
    if first:
        owner.free_trial_used_at = datetime.now(UTC)
    await create_subscription(session, org.id, free_credits=first)
    audit.record(
        session,
        action=ORG_CREATED,
        entity_type="organization",
        entity_id=org.id,
        organization_id=org.id,
        actor_user_id=owner.id,
        after={"name": name, "timezone": timezone},
        request=request,
    )
    return org, member
