"""Usage metering and plan limits (Phase 9, ADR 0010).

Usage comes only from persisted events:
- `calls`: provider-billed seconds (`billed_duration_s`, talk time when the provider sent none)
  and the provider's cost, by the UTC day the call ended;
- `usage_records`: STT seconds, LLM and analysis tokens, TTS characters, one row per call and
  metric, written by the voice-engine and the analysis worker.

`aggregate_daily` rebuilds `usage_daily` for a range of days from those rows (idempotent: it
replaces the range), so the totals always reconcile with the call records.

Limits: minutes per period, concurrent calls, agents, seats. Minutes are counted live from
`calls` (not the daily table), so a limit is never late. A missing subscription (only possible
for rows made outside the app) gets the trial plan's limits.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_UP, Decimal

from sqlalchemy import Date, cast, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.agents.models import Agent
from app.modules.billing import razorpay
from app.modules.billing.models import AddonPrice, CreditPurchase, Plan, Subscription, UsageDaily
from app.modules.calls.costs import UsageItem, call_cost
from app.modules.calls.models import Call
from app.modules.campaigns.models import CallSlot
from app.modules.conversations.models import UsageRecord
from app.modules.members.models import Invitation, OrganizationMember

DEFAULT_PLAN = "trial"
INACTIVE = ("cancelled",)

# Metrics derived from `calls` (the rest come from usage_records as they are).
CALL_MINUTES = "call_minutes"
TELEPHONY_COST = "telephony_cost"
# Credits: 1 credit = 1 minute of calls. Things other than calls that cost credits (building a
# lead web page: 2) are a usage_records row with this metric and no call; they count against
# the same monthly minutes as calls do.
CREDITS_SPENT = "credits_spent"

log = logging.getLogger(__name__)


def month_start(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def add_month(at: datetime) -> datetime:
    y, m = (at.year + 1, 1) if at.month == 12 else (at.year, at.month + 1)
    for day in (at.day, 30, 29, 28):
        try:
            return at.replace(year=y, month=m, day=day)
        except ValueError:
            continue
    raise ValueError(at)  # pragma: no cover


def roll_period(sub: Subscription, now: datetime) -> bool:
    """Move a finished period forward to the one containing `now`. True when it moved."""
    moved = False
    while sub.current_period_end <= now:
        sub.current_period_start = sub.current_period_end
        sub.current_period_end = add_month(sub.current_period_start)
        moved = True
    return moved


async def plan_by_code(session: AsyncSession, code: str) -> Plan:
    plan = await session.scalar(select(Plan).where(Plan.code == code, Plan.active.is_(True)))
    if plan is None:
        raise AppError("plan_not_found", "There is no such plan.", 404)
    return plan


async def create_subscription(
    session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None, code: str = DEFAULT_PLAN
) -> Subscription:
    """New organizations start on the trial plan (the caller has set the tenant)."""
    at = now or datetime.now(UTC)
    plan = await plan_by_code(session, code)
    start = month_start(at)
    sub = Subscription(
        organization_id=org_id,
        plan_id=plan.id,
        status="trialing" if plan.price_inr_month == 0 else "active",
        provider="manual",
        current_period_start=start,
        current_period_end=add_month(start),
    )
    session.add(sub)
    await session.flush()
    return sub


@dataclass
class PlanState:
    plan: Plan
    subscription: Subscription | None
    period_start: datetime
    period_end: datetime


async def plan_state(
    session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None
) -> PlanState:
    at = now or datetime.now(UTC)
    sub = await session.scalar(select(Subscription).where(Subscription.organization_id == org_id))
    if sub is None:
        start = month_start(at)
        return PlanState(await plan_by_code(session, DEFAULT_PLAN), None, start, add_month(start))
    roll_period(sub, at)  # in memory; saved if the caller commits
    plan = await session.get(Plan, sub.plan_id)
    assert plan is not None  # noqa: S101  (FK)
    return PlanState(plan, sub, sub.current_period_start, sub.current_period_end)


def billed_seconds() -> ColumnElement[int]:
    return func.coalesce(Call.billed_duration_s, Call.duration_s, 0)


async def minutes_used(
    session: AsyncSession, org_id: uuid.UUID, start: datetime, end: datetime
) -> Decimal:
    """Credits used in the period: call minutes plus credits spent on other things."""
    seconds = await session.scalar(
        select(func.coalesce(func.sum(billed_seconds()), 0)).where(
            Call.organization_id == org_id, Call.ended_at >= start, Call.ended_at < end
        )
    )
    spent = await session.scalar(
        select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
            UsageRecord.organization_id == org_id,
            UsageRecord.metric == CREDITS_SPENT,
            UsageRecord.created_at >= start,
            UsageRecord.created_at < end,
        )
    )
    return (Decimal(int(seconds or 0)) / 60 + Decimal(spent or 0)).quantize(Decimal("0.001"))


async def bought_credits(
    session: AsyncSession, org_id: uuid.UUID, start: datetime, end: datetime
) -> int:
    """Credits bought (paid) in the period: they add to that period's allowance."""
    total = await session.scalar(
        select(func.coalesce(func.sum(CreditPurchase.credits), 0)).where(
            CreditPurchase.organization_id == org_id,
            CreditPurchase.status == "paid",
            CreditPurchase.paid_at >= start,
            CreditPurchase.paid_at < end,
        )
    )
    return int(total or 0)


async def period_allowance(session: AsyncSession, org_id: uuid.UUID, st: PlanState) -> int:
    """This period's credits: the plan's minutes plus credits bought in the period."""
    return st.plan.minutes_per_month + await bought_credits(
        session, org_id, st.period_start, st.period_end
    )


async def credits_left(
    session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None
) -> Decimal:
    st = await plan_state(session, org_id, now)
    used = await minutes_used(session, org_id, st.period_start, st.period_end)
    return Decimal(await period_allowance(session, org_id, st)) - used


async def charge_credits(
    session: AsyncSession, org_id: uuid.UUID, amount: int, source: str, now: datetime | None = None
) -> None:
    """Spend `amount` credits now, or refuse (402) when fewer are left. In the caller's
    transaction, so a failed action that rolls back is not charged."""
    at = now or datetime.now(UTC)
    if await credits_left(session, org_id, at) < amount:
        raise AppError(
            "plan_credits_exhausted",
            f"This needs {amount} credits and fewer are left this month.",
            402,
            {"needed": amount},
        )
    session.add(
        UsageRecord(
            organization_id=org_id,
            call_id=None,
            metric=CREDITS_SPENT,
            quantity=Decimal(amount),
            unit="credits",
            source=source,
            usage_date=at.date(),
        )
    )


async def credit_value_inr(
    session: AsyncSession, settings: ApiSettings, org_id: uuid.UUID, now: datetime | None = None
) -> Decimal:
    """What one credit is worth to this org, in rupees: its plan's price per minute. A free plan
    has no price, so the first credit pack's price per credit is used."""
    plan = (await plan_state(session, org_id, now)).plan
    if plan.price_inr_month > 0 and plan.minutes_per_month > 0:
        return plan.price_inr_month / plan.minutes_per_month
    packs = await razorpay.packs(session, settings)
    return Decimal(packs[0].rupees) / packs[0].credits if packs else Decimal(5)


async def charge_test(
    session: AsyncSession,
    settings: ApiSettings,
    org_id: uuid.UUID,
    usage: list[UsageItem],
    source: str,
    *,
    record_id: uuid.UUID | None = None,
) -> Decimal:
    """Take the credits a console test used: what the AI vendors charge for `usage` (no phone or
    hosting cost), turned into credits and rounded up to 0.001. The work is already done, so this
    never refuses: `require_can_dial` before the test does. The same `record_id` is charged
    once. Returns the credits."""
    cost = call_cost(
        settings,
        provider_cost=None,
        provider_currency=None,
        billed_s=None,
        duration_s=None,
        usage=usage,
    )
    if cost.notes:
        log.warning("test usage without a price", extra={"notes": cost.notes, "source": source})
    rupees = sum((line.amount_inr for line in cost.lines), Decimal(0))
    if rupees <= 0:
        return Decimal(0)
    at = datetime.now(UTC)
    credits = (rupees / await credit_value_inr(session, settings, org_id, at)).quantize(
        Decimal("0.001"), rounding=ROUND_UP
    )
    await session.execute(
        insert(UsageRecord)
        .values(
            id=record_id or uuid.uuid4(),
            organization_id=org_id,
            call_id=None,
            metric=CREDITS_SPENT,
            quantity=credits,
            unit="credits",
            source=source,
            usage_date=at.date(),
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    return credits


async def dial_block_reason(
    session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None
) -> str | None:
    """Why this org may not start another call now (None = it may). Used by the dispatcher
    (campaign calls wait) and the test-call API (refused with a message)."""
    st = await plan_state(session, org_id, now)
    if st.subscription is not None and st.subscription.status in INACTIVE:
        return "subscription_inactive"
    used = await minutes_used(session, org_id, st.period_start, st.period_end)
    if used >= await period_allowance(session, org_id, st):
        return "minutes_exhausted"
    return None


BLOCK_MESSAGES = {
    "subscription_inactive": "The subscription is cancelled. Choose a plan in Billing & usage.",
    "minutes_exhausted": (
        "This month's credits are used up. Buy more credits in Billing, or calls start again "
        "next period."
    ),
}


async def require_can_dial(session: AsyncSession, org_id: uuid.UUID) -> None:
    reason = await dial_block_reason(session, org_id)
    if reason:
        raise AppError(f"plan_{reason}", BLOCK_MESSAGES[reason], 402)


async def concurrency_limit(session: AsyncSession, org_id: uuid.UUID) -> int:
    return (await plan_state(session, org_id)).plan.max_concurrent_calls


async def agents_count(session: AsyncSession, org_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Agent)
            .where(Agent.organization_id == org_id, Agent.deleted_at.is_(None))
        )
        or 0
    )


async def seats_count(session: AsyncSession, org_id: uuid.UUID, now: datetime) -> int:
    members = await session.scalar(
        select(func.count())
        .select_from(OrganizationMember)
        .where(OrganizationMember.organization_id == org_id)
    )
    pending = await session.scalar(
        select(func.count())
        .select_from(Invitation)
        .where(
            Invitation.organization_id == org_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
        )
    )
    return int(members or 0) + int(pending or 0)


async def require_agent_room(session: AsyncSession, org_id: uuid.UUID) -> None:
    plan = (await plan_state(session, org_id)).plan
    if await agents_count(session, org_id) >= plan.max_agents:
        raise AppError(
            "plan_limit_agents",
            f"Your {plan.name} plan allows {plan.max_agents} agents. "
            "Delete one or choose a bigger plan.",
            402,
        )


async def require_seat_room(session: AsyncSession, org_id: uuid.UUID) -> None:
    """Members plus pending invitations must stay within the plan's seats."""
    plan = (await plan_state(session, org_id)).plan
    if await seats_count(session, org_id, datetime.now(UTC)) >= plan.max_seats:
        raise AppError(
            "plan_limit_seats",
            f"Your {plan.name} plan allows {plan.max_seats} people (members and pending "
            "invitations). Remove someone or choose a bigger plan.",
            402,
        )


# ---------- daily aggregation ----------


async def aggregate_daily(
    session: AsyncSession, org_id: uuid.UUID, day_from: date, day_to: date
) -> int:
    """Rebuild usage_daily for [day_from, day_to] (UTC days) from the persisted events.
    Returns the number of rows written. The caller has set the tenant and commits."""
    await session.execute(
        delete(UsageDaily).where(
            UsageDaily.organization_id == org_id,
            UsageDaily.usage_date >= day_from,
            UsageDaily.usage_date <= day_to,
        )
    )
    n = 0
    # 1) usage_records as they are (STT, LLM, TTS, analysis tokens).
    rec = (
        await session.execute(
            select(
                UsageRecord.usage_date,
                UsageRecord.metric,
                UsageRecord.unit,
                func.sum(UsageRecord.quantity),
                func.count(func.distinct(UsageRecord.call_id)),
            )
            .where(
                UsageRecord.organization_id == org_id,
                UsageRecord.usage_date >= day_from,
                UsageRecord.usage_date <= day_to,
            )
            .group_by(UsageRecord.usage_date, UsageRecord.metric, UsageRecord.unit)
        )
    ).all()
    rows = [
        {"usage_date": d, "metric": m, "unit": u, "quantity": q, "calls": c}
        for d, m, u, q, c in rec
    ]
    # 2) call minutes and telephony cost from the calls themselves (UTC end day).
    day = cast(func.timezone("UTC", Call.ended_at), Date)
    calls = (
        await session.execute(
            select(
                day,
                func.sum(billed_seconds()),
                func.count(),
                func.sum(Call.cost_amount),
                func.count(Call.cost_amount),
            )
            .where(
                Call.organization_id == org_id,
                Call.ended_at.is_not(None),
                day >= day_from,
                day <= day_to,
            )
            .group_by(day)
        )
    ).all()
    for d, seconds, count, cost, with_cost in calls:
        if int(seconds or 0) > 0:
            minutes = (Decimal(int(seconds)) / 60).quantize(Decimal("0.001"))
            rows.append(
                {"usage_date": d, "metric": CALL_MINUTES, "unit": "minutes",
                 "quantity": minutes, "calls": int(count)}
            )  # fmt: skip
        if with_cost:
            rows.append(
                {"usage_date": d, "metric": TELEPHONY_COST, "unit": "currency",
                 "quantity": Decimal(cost or 0).quantize(Decimal("0.001")), "calls": int(with_cost)}
            )  # fmt: skip
    for r in rows:
        await session.execute(
            insert(UsageDaily).values(id=uuid.uuid4(), organization_id=org_id, **r)
        )
        n += 1
    return n


async def period_usage(
    session: AsyncSession, org_id: uuid.UUID, start: datetime, end: datetime
) -> dict[str, dict[str, object]]:
    """Totals per metric over a period, from usage_daily."""
    rows = (
        await session.execute(
            select(
                UsageDaily.metric,
                UsageDaily.unit,
                func.sum(UsageDaily.quantity),
                func.sum(UsageDaily.calls),
            )
            .where(
                UsageDaily.organization_id == org_id,
                UsageDaily.usage_date >= start.date(),
                UsageDaily.usage_date < end.date(),
            )
            .group_by(UsageDaily.metric, UsageDaily.unit)
        )
    ).all()
    return {m: {"unit": u, "quantity": str(q), "calls": int(c or 0)} for m, u, q, c in rows}


async def daily_minutes(
    session: AsyncSession, org_id: uuid.UUID, start: datetime, end: datetime
) -> list[dict[str, object]]:
    rows = dict(
        (
            await session.execute(
                select(UsageDaily.usage_date, UsageDaily.quantity).where(
                    UsageDaily.organization_id == org_id,
                    UsageDaily.metric == CALL_MINUTES,
                    UsageDaily.usage_date >= start.date(),
                    UsageDaily.usage_date < end.date(),
                )
            )
        ).all()
    )
    today = datetime.now(UTC).date()
    out = []
    d = start.date()
    while d < end.date() and d <= today:
        out.append({"day": d.isoformat(), "minutes": float(rows.get(d, 0))})
        d += timedelta(days=1)
    return out


async def live_calls(session: AsyncSession, org_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(CallSlot)
            .where(CallSlot.organization_id == org_id, CallSlot.expires_at >= func.now())
        )
        or 0
    )


async def last_aggregated(session: AsyncSession, org_id: uuid.UUID) -> datetime | None:
    return await session.scalar(
        select(func.max(UsageDaily.updated_at)).where(UsageDaily.organization_id == org_id)
    )


# ---- monthly add-ons (migration 0018) ----

ADDONS = {"inbound": "Incoming calls"}


def addon_kind(code: str) -> str:
    return f"addon_{code}"


async def addon_price(session: AsyncSession, code: str) -> AddonPrice:
    price = await session.get(AddonPrice, code) if code in ADDONS else None
    if price is None:
        raise AppError("unknown_addon", "That add-on doesn't exist.", 404)
    return price


async def addon_until(session: AsyncSession, org_id: uuid.UUID, code: str) -> datetime | None:
    """End of the add-on's paid time (periods are back to back, so the latest end)."""
    end: datetime | None = await session.scalar(
        select(func.max(CreditPurchase.ends_at)).where(
            CreditPurchase.organization_id == org_id,
            CreditPurchase.kind == addon_kind(code),
            CreditPurchase.status == "paid",
        )
    )
    return end


async def addon_active(
    session: AsyncSession, org_id: uuid.UUID, code: str, now: datetime | None = None
) -> bool:
    end = await addon_until(session, org_id, code)
    return end is not None and end > (now or datetime.now(UTC))


async def inbound_allowed(
    session: AsyncSession, settings: ApiSettings, org_id: uuid.UUID, now: datetime | None = None
) -> bool:
    """May this business's numbers answer incoming calls (the monthly add-on)?"""
    if not settings.inbound_addon_required:
        return True
    return await addon_active(session, org_id, "inbound", now)


async def start_addon_period(
    session: AsyncSession, purchase: CreditPurchase, now: datetime
) -> None:
    """A paid add-on purchase covers `days` from the later of now and the current end."""
    code = purchase.kind.removeprefix("addon_")
    end = await addon_until(session, purchase.organization_id, code)
    start = end if end is not None and end > now else now
    purchase.starts_at = start
    purchase.ends_at = start + timedelta(days=purchase.days or 30)
