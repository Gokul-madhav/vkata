"""Which numbers may be dialled while the local dial guard is on (telephony/factory.py).

The guard exists so a development server with a real phone provider can't ring strangers. It
lets through DIAL_ALLOWLIST, the org's own approved test numbers, a test call whose caller
ticked that the person agreed, and instant leads (stored only with the person's consent)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
