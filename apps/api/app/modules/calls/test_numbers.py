"""Which numbers may be dialled while the local dial guard is on (telephony/factory.py).

The guard exists so a development server with a real phone provider can't ring strangers. It
lets through DIAL_ALLOWLIST and the org's own approved test numbers (Calls page, added with
consent)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.calls.models import TestNumber

NOT_A_TEST_NUMBER = (
    "Add this number to your test numbers first (Calls page: Make a call, then Save number only). "
    "The person must agree to receive test calls."
)


async def is_test_number(session: AsyncSession, org_id: uuid.UUID, e164: str) -> bool:
    row = await session.execute(
        select(TestNumber.id).where(TestNumber.organization_id == org_id, TestNumber.e164 == e164)
    )
    return row.first() is not None


async def require_diallable(
    session: AsyncSession, settings: ApiSettings, org_id: uuid.UUID, e164: str, *, field: str
) -> None:
    """Refuse now, with the fix, a number the dial guard would refuse minutes later."""
    if not settings.dial_guard_on or e164 in settings.dial_allowlist_set:
        return
    if not await is_test_number(session, org_id, e164):
        raise AppError("not_a_test_number", NOT_A_TEST_NUMBER, 422, {"field": field})
