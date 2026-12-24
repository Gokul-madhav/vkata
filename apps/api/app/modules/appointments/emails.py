"""Email to the business when a customer books, or cancels, on the public page: nobody was on
the phone, so nobody would know. One each time, to the owner, admins and managers, unless the
business switched it off in the booking hours. Sent after the answer to the customer."""

from __future__ import annotations

from collections.abc import Sequence

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import rate_limit
from app.common.email import EmailMessage, EmailSender
from app.common.rate_limit import Limit
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.appointments.service import settings_of
from app.modules.auth.models import User
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization

STAFF = (Role.OWNER.value, Role.ADMIN.value, Role.MANAGER.value)
MAX_PEOPLE = 10


async def booking_emails(
    session: AsyncSession,
    settings: ApiSettings,
    redis: Redis,
    org: Organization,
    *,
    when: str,
    name: str,
    cancelled: bool = False,
) -> list[EmailMessage]:
    """Written while the booking's transaction is open; nothing is sent here."""
    if not settings_of(org).email_bookings:
        return []
    try:  # somebody filling the calendar must not fill the mailbox too
        limit = Limit.parse("booking_mail", settings.rate_booking_mail)
        await rate_limit.hit(redis, limit, str(org.id))
    except AppError:
        return []
    people = await session.scalars(
        select(User.email)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.role.in_(STAFF),
            User.email_verified_at.is_not(None),
        )
        .order_by(OrganizationMember.created_at)
        .limit(MAX_PEOPLE)
    )
    who = " ".join(name.split())
    did = "cancelled an online booking" if cancelled else "booked online"
    text = (
        f"{who} {did}.\n\nWhen: {when}\n\nPhone number and details are in your calendar:\n"
        f"{settings.web_base_url}/calendar\n\nDon't want these emails? Switch them off under "
        "Calendar, Booking hours.\n\nVakta"
    )
    subject = f"{'Online booking cancelled' if cancelled else 'New online booking'}: {when}"
    return [EmailMessage(email, subject, text) for email in people]


async def send_all(sender: EmailSender, messages: Sequence[EmailMessage]) -> None:
    for message in messages:
        await sender.send(message)
