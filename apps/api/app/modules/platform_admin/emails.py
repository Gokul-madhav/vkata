"""Emails about documents and calling numbers: to a business's owners what the platform admin
decided (only when the answer changed), and to the platform admins what waits for them
(PLATFORM_ADMIN_EMAILS). Sent after the change is saved."""

from __future__ import annotations

import uuid
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.email import EmailMessage, EmailSender
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.auth.models import User
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization


class News(NamedTuple):
    subject: str
    text: str


def _why(reason: str | None) -> str:
    return f"\n\nReason: {reason}" if reason else ""


def kyc_news(before: str | None, after: str | None, reason: str | None = None) -> News | None:
    if after == before:
        return None
    if after == "approved":
        return News(
            "Your business documents are approved",
            "Your business documents are approved. See what is left to do before your first "
            "calls to customers:",
        )
    if after == "rejected":
        return News(
            "Your business documents need a change",
            f"We could not approve your business documents.{_why(reason)}\n\nIf you don't "
            "know what to change, ask us through our contact page. Send them again here:",
        )
    return None


def header_news(
    number: str, before: str | None, after: str, reason: str | None = None
) -> News | None:
    """A number is ready to call from when its DLT header is approved (landlines need none)."""
    ready, was_ready = (s in ("approved", "not_required") for s in (after, before))
    if ready and not was_ready:
        return News(
            "Your calling number is ready",
            f"Your calling number {number} is approved. Your agent can use it for calls:",
        )
    if after == "rejected" and before != "rejected":
        return News(
            "Your calling number was not approved",
            f"Your calling number {number} was not approved, so no calls can be made from it."
            f"{_why(reason)}\n\nNot clear? Ask us through our contact page. Your numbers:",
        )
    return None


async def _business(session: AsyncSession, org_id: uuid.UUID) -> str:
    # One line: the name goes into a subject.
    return " ".join((await session.get_one(Organization, org_id)).name.split())


async def documents_wait(session: AsyncSession, org_id: uuid.UUID) -> News:
    name = await _business(session, org_id)
    return News(
        f"Check the documents of {name}",
        f"{name} sent its business documents for checking. Approve or reject them here:",
    )


async def number_waits(session: AsyncSession, org_id: uuid.UUID, number: str) -> News:
    name = await _business(session, org_id)
    return News(
        f"Check a calling number of {name}",
        f"{name} added the calling number {number}. Approve or reject it here:",
    )


async def tell_admins(sender: EmailSender, settings: ApiSettings, news: News | None) -> None:
    if news is None:
        return
    for email in sorted(settings.platform_admin_set):
        text = f"{news.text}\n{settings.web_base_url}/admin\n\nVakta"
        await sender.send(EmailMessage(email, news.subject, text))


async def tell_owners(
    session: AsyncSession,
    sender: EmailSender,
    settings: ApiSettings,
    org_id: uuid.UUID,
    news: News | None,
) -> None:
    if news is None:
        return
    await set_tenant(session, org_id=org_id)  # the save ended the transaction
    owners = await session.scalars(
        select(User)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.role == Role.OWNER.value,
        )
    )
    link = f"{settings.web_base_url}/settings/compliance"
    for user in owners.all():
        text = f"Hi {user.full_name},\n\n{news.text}\n{link}\n\nVakta"
        await sender.send(EmailMessage(user.email, news.subject, text))
