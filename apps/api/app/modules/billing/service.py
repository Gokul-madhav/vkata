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
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Date, and_, case, cast, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.modules.agents.models import Agent
from app.modules.billing import razorpay
from app.modules.billing.models import AddonPrice, CreditPurchase, Plan, Subscription, UsageDaily
from app.modules.calls.costs import UsageItem, call_cost
from app.modules.calls.models import IN_FLIGHT_STATUSES, Call
from app.modules.campaigns.models import CallSlot
from app.modules.conversations.models import UsageRecord
from app.modules.members.models import Invitation, OrganizationMember
from app.modules.organizations.models import Organization

DEFAULT_PLAN = "trial"
INACTIVE = ("cancelled",)
PULSE_S = 30  # phone calls are billed in 30 s steps
MIN_CALL_S = 60  # less credit than this: no call is started
GOODBYE_S = 10
LONGEST_CALL_S = 7200  # far above the longest an agent may talk (30 min) and a transfer

# Metrics derived from `calls` (the rest come from usage_records as they are).
CALL_MINUTES = "call_minutes"
TELEPHONY_COST = "telephony_cost"
# Credits: 1 credit = 1 minute of calls. Things other than calls that cost credits (building a
# lead web page: 2) are a usage_records row with this metric and no call; they count against
# the same monthly minutes as calls do.
CREDITS_SPENT = "credits_spent"
ADMIN_SET = "admin_set"  # the platform admin set the credits left
REFUND = "refund"  # unused credits of a refunded pack, taken back (below 0)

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
    session: AsyncSession,
    org_id: uuid.UUID,
    now: datetime | None = None,
    code: str = DEFAULT_PLAN,
    *,
    free_credits: bool = True,
) -> Subscription:
    """New organizations start on the free plan (the caller has set the tenant)."""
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
        free_credits=free_credits,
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
    plan_credits: int  # what the plan gives in this period


async def _plan_credits(
    session: AsyncSession, org_id: uuid.UUID, plan: Plan, sub: Subscription | None, start: datetime
) -> int:
    """A paid plan gives its credits every month. The free plan gives them once, and only to an
    owner's first business: this period gets what was not used before it (plan credits are used
    before bought ones). Part of a credit counts as a whole one."""
    if plan.price_inr_month > 0:
        return plan.minutes_per_month
    if sub is not None and not sub.free_credits:
        return 0
    before = await minutes_used(session, org_id, datetime(2000, 1, 1, tzinfo=UTC), start)
    # Credits the platform admin took away don't come back with a new month.
    month = func.date_trunc("month", func.timezone("UTC", CreditPurchase.paid_at))
    changes = await session.scalars(
        select(func.sum(CreditPurchase.credits))
        .where(
            CreditPurchase.organization_id == org_id,
            CreditPurchase.status == "paid",
            CreditPurchase.pack.in_(("admin_grant", ADMIN_SET)),
            CreditPurchase.paid_at < start,
        )
        .group_by(month)
    )
    taken = sum(-int(c) for c in changes if c < 0)
    return max(0, math.ceil(plan.minutes_per_month - before - taken))


async def plan_state(
    session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None
) -> PlanState:
    at = now or datetime.now(UTC)
    sub = await session.scalar(select(Subscription).where(Subscription.organization_id == org_id))
    if sub is None:
        start = month_start(at)
        plan = await plan_by_code(session, DEFAULT_PLAN)
        free = await _plan_credits(session, org_id, plan, None, start)
        return PlanState(plan, None, start, add_month(start), free)
    roll_period(sub, at)  # in memory; saved if the caller commits
    if sub.paid_until is not None and sub.paid_until <= at:  # the bought month is over
        sub.plan_id = (await plan_by_code(session, DEFAULT_PLAN)).id
        sub.paid_until, sub.status = None, "trialing"
    current = await session.get(Plan, sub.plan_id)
    assert current is not None  # noqa: S101  (FK)
    start = sub.current_period_start
    given = await _plan_credits(session, org_id, current, sub, start)
    return PlanState(current, sub, start, sub.current_period_end, given)


def billed_seconds() -> ColumnElement[int]:
    """Talk time the business pays for. Nothing when our side failed: the voice never started
    or broke down, the voice vendor had no credits, or we lost track of the call. (What the
    phone company charged us stays on the call, in `billed_duration_s` and `cost_amount`.)"""
    our_fault = or_(
        func.coalesce(Call.end_reason, "").in_(("vendor_credits", "technical")),
        func.coalesce(Call.error["no_charge"].astext, "") == "true",
    )
    # No call lasts this long: an old version counted the days until a lost call was noticed.
    unmeasured = and_(
        Call.billed_duration_s.is_(None), func.coalesce(Call.duration_s, 0) > LONGEST_CALL_S
    )
    return case(
        (or_(our_fault, unmeasured), 0),
        else_=func.coalesce(Call.billed_duration_s, Call.duration_s, 0),
    )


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
    return st.plan_credits + await bought_credits(session, org_id, st.period_start, st.period_end)


async def credits_left(
    session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None
) -> Decimal:
    st = await plan_state(session, org_id, now)
    used = await minutes_used(session, org_id, st.period_start, st.period_end)
    return Decimal(await period_allowance(session, org_id, st)) - used


async def _lock_credits(session: AsyncSession, org_id: uuid.UUID) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"credits:{org_id}"))))


async def charge_credits(
    session: AsyncSession, org_id: uuid.UUID, amount: int, source: str, now: datetime | None = None
) -> None:
    """Spend `amount` credits now, or refuse (402) when fewer are left. Credits held by calls
    that are running are not free, and nobody else can spend them until the caller commits. In
    the caller's transaction, so a failed action that rolls back is not charged."""
    at = now or datetime.now(UTC)
    await _lock_credits(session, org_id)
    await require_free_credits(session, org_id, amount, at)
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


async def require_free_credits(
    session: AsyncSession, org_id: uuid.UUID, amount: int, now: datetime | None = None
) -> None:
    """Refuse (402) when fewer than `amount` credits are left, or a running call holds them."""
    left = await credits_left(session, org_id, now)
    held = Decimal(await reserved_seconds(session, org_id)) / 60
    if left - held < amount <= left:
        raise AppError("plan_credits_held", BLOCK_MESSAGES["credits_held"], 402, {"needed": amount})
    if left < amount:
        raise AppError(
            "plan_credits_exhausted",
            f"This needs {amount} credits and fewer are left this month.",
            402,
            {"needed": amount},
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


async def charge_usage(
    session: AsyncSession,
    settings: ApiSettings,
    org_id: uuid.UUID,
    usage: list[UsageItem],
    source: str,
    *,
    record_id: uuid.UUID | None = None,
) -> Decimal:
    """Take the credits AI work used (tests, agent builder, assistant): what the AI vendors
    charge for `usage` (no phone or hosting cost), turned into credits and rounded up to 0.001.
    The work is already done, so this never refuses: `require_credits` before the work does.
    The same `record_id` is charged once. Returns the credits."""
    cost = call_cost(
        settings,
        provider_cost=None,
        provider_currency=None,
        billed_s=None,
        duration_s=None,
        usage=usage,
    )
    if cost.notes:
        log.warning("AI usage without a price", extra={"notes": cost.notes, "source": source})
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


async def reserved_seconds(
    session: AsyncSession, org_id: uuid.UUID, but: uuid.UUID | None = None
) -> int:
    """Credit held by calls that are running now (other than `but`)."""
    stmt = select(func.coalesce(func.sum(Call.reserved_s), 0)).where(
        Call.organization_id == org_id, Call.status.in_(IN_FLIGHT_STATUSES)
    )
    if but is not None:
        stmt = stmt.where(Call.id != but)
    return int(await session.scalar(stmt) or 0)


async def free_call_seconds(
    session: AsyncSession, org_id: uuid.UUID, now: datetime, but: uuid.UUID | None = None
) -> int:
    """Seconds of credit not used and not held, in whole 30 s phone pulses."""
    left = int(await credits_left(session, org_id, now) * 60)
    return max(0, left - await reserved_seconds(session, org_id, but)) // PULSE_S * PULSE_S


async def reserve_call(
    session: AsyncSession, call: Call, want_s: int, now: datetime | None = None
) -> bool:
    """Hold credit for one call before it starts, so calls running together can't use more than
    is left. The call may last no longer than what it holds. False = under a minute is free.
    One at a time per business (advisory lock until the caller commits)."""
    org_id = call.organization_id
    await _lock_credits(session, org_id)
    free = await free_call_seconds(session, org_id, now or datetime.now(UTC), call.id)
    if free < MIN_CALL_S:
        return False
    call.reserved_s = min(want_s, free)
    await session.flush()
    return True


def talk_limit_s(call: Call, max_s: int) -> int:
    """How long the agent may talk: its own limit, or less when little credit was left. It ends
    a little before the held credit does, to leave time for the goodbye."""
    if call.reserved_s is None:
        return max_s
    return min(max_s, max(PULSE_S, call.reserved_s - GOODBYE_S))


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
    if await free_call_seconds(session, org_id, now or datetime.now(UTC)) < MIN_CALL_S:
        held = await reserved_seconds(session, org_id)
        return "credits_held" if held else "minutes_exhausted"
    return None


BLOCK_MESSAGES = {
    "subscription_inactive": "The subscription is cancelled. Choose a plan in Billing & usage.",
    "minutes_exhausted": (
        "Your credits are used up. Buy credits or a plan in Billing. A paid plan gives new "
        "credits every month."
    ),
    "credits_held": "Calls running now are using the credits that are left. Try again when "
    "they end, or buy more credits in Billing.",
}


async def require_can_dial(session: AsyncSession, org_id: uuid.UUID) -> None:
    reason = await dial_block_reason(session, org_id)
    if reason:
        raise AppError(f"plan_{reason}", BLOCK_MESSAGES[reason], 402)


async def require_credits(session: AsyncSession, org_id: uuid.UUID) -> None:
    """Before AI work that costs a small part of a credit (tests, agent builder, assistant)."""
    if await credits_left(session, org_id) <= 0:
        raise AppError("plan_minutes_exhausted", BLOCK_MESSAGES["minutes_exhausted"], 402)


async def agent_limit(session: AsyncSession, org_id: uuid.UUID, plan: Plan) -> int:
    """How many agents: the platform admin's limit for this business, else the plan's."""
    own = await session.scalar(select(Organization.max_agents).where(Organization.id == org_id))
    return own if own is not None else plan.max_agents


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
    limit = await agent_limit(session, org_id, plan)
    if await agents_count(session, org_id) >= limit:
        raise AppError(
            "plan_limit_agents",
            f"Your {plan.name} plan allows {limit} {'agent' if limit == 1 else 'agents'}. "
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
    """For the chart: call minutes per day as the business lives it (its own time zone). Always
    whole days, also the first and the last: a billing month that starts at midnight UTC starts
    at 5:30 in the morning in India, and the calls before that belong to the same day."""
    name = await session.scalar(select(Organization.timezone).where(Organization.id == org_id))
    zone = ZoneInfo(name or "Asia/Kolkata")
    day = cast(func.timezone(zone.key, Call.ended_at), Date)
    d = start.astimezone(zone).date()
    last = min(end - timedelta(seconds=1), datetime.now(UTC)).astimezone(zone).date()
    since = datetime.combine(d, time.min, zone)
    until = datetime.combine(last + timedelta(days=1), time.min, zone)
    rows = await session.execute(
        select(day, func.sum(billed_seconds()))
        .where(Call.organization_id == org_id, Call.ended_at >= since, Call.ended_at < until)
        .group_by(day)
    )
    minutes = {on: int(seconds or 0) / 60 for on, seconds in rows.all()}
    out: list[dict[str, object]] = []
    while d <= last:
        out.append({"day": d.isoformat(), "minutes": round(minutes.get(d, 0), 3)})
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


async def lock_billing(session: AsyncSession, org_id: uuid.UUID) -> None:
    """One paid change at a time per business, until the caller commits. What this session had
    read of the subscription may be old by now: read it again."""
    # key_share (FOR NO KEY UPDATE): a new purchase row already holds a shared lock on its
    # business, so two at once would wait for each other for ever with a plain FOR UPDATE.
    await session.get(Organization, org_id, with_for_update={"key_share": True})
    await session.scalar(
        select(Subscription)
        .where(Subscription.organization_id == org_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def start_plan_period(session: AsyncSession, purchase: CreditPurchase, now: datetime) -> None:
    """A month of a plan was paid. The same plan bought again adds a month at its end. Another
    plan starts now, with a fresh month; bought credits that are not used yet move along."""
    org_id = purchase.organization_id
    await lock_billing(session, org_id)
    plan = await session.scalar(select(Plan).where(Plan.code == purchase.pack))
    if plan is None:  # plans are hidden, never deleted
        raise AppError("plan_not_found", "There is no such plan.", 404)
    st = await plan_state(session, org_id, now)
    sub = st.subscription or await create_subscription(session, org_id, now)
    if sub.plan_id == plan.id and sub.paid_until is not None:
        purchase.starts_at = sub.paid_until
        sub.paid_until = add_month(sub.paid_until)
        purchase.ends_at = sub.paid_until
        return
    await fresh_month(session, org_id, st, sub, now)
    sub.plan_id, sub.status, sub.cancel_at_period_end = plan.id, "active", False
    sub.paid_until = sub.current_period_end
    purchase.starts_at, purchase.ends_at = now, sub.paid_until


async def fresh_month(
    session: AsyncSession, org_id: uuid.UUID, st: PlanState, sub: Subscription, now: datetime
) -> None:
    """A new plan starts now with its full credits: what was used, or taken away by the platform
    admin, belongs to the old plan. Bought credits that are not used yet move along."""
    bought = await bought_credits(session, org_id, st.period_start, st.period_end)
    used = await minutes_used(session, org_id, st.period_start, st.period_end)
    # The plan's own credits are used first.
    keep = int(min(Decimal(bought), max(Decimal(0), st.plan_credits + bought - used)))
    sub.current_period_start, sub.current_period_end = now, add_month(now)
    if keep > 0:
        session.add(
            CreditPurchase(
                organization_id=org_id,
                pack="carried_over",
                credits=keep,
                amount_paise=0,
                currency="INR",
                provider_order_id=f"carry_{uuid.uuid4().hex}",
                status="paid",
                paid_at=now,
            )
        )


async def take_back_refunded(session: AsyncSession, purchase: CreditPurchase, now: datetime) -> int:
    """A credit pack was refunded in full: take away what is not used of it, once. The credits
    left never go below 0, and a pack from an earlier month has nothing left to take."""
    org_id = purchase.organization_id
    await lock_billing(session, org_id)
    st = await plan_state(session, org_id, now)
    if purchase.paid_at is None:
        return 0
    there = purchase.credits
    if purchase.paid_at < st.period_start:
        # Gone with its month, unless a plan bought in that month moved it along.
        there = 0
        if month_start(purchase.paid_at) == month_start(st.period_start):
            moved = await session.scalar(
                select(func.coalesce(func.sum(CreditPurchase.credits), 0)).where(
                    CreditPurchase.organization_id == org_id,
                    CreditPurchase.pack == "carried_over",
                    CreditPurchase.paid_at >= st.period_start,
                )
            )
            there = min(purchase.credits, int(moved or 0))
    take = min(there, max(0, math.floor(await credits_left(session, org_id, now))))
    if take > 0:
        session.add(
            CreditPurchase(
                organization_id=org_id,
                pack=REFUND,
                credits=-take,
                amount_paise=0,
                currency=purchase.currency,
                provider_order_id=refund_ref(purchase.id),  # unique: a second one can't be saved
                status="paid",
                paid_at=now,
            )
        )
    return take


def refund_ref(purchase_id: uuid.UUID) -> str:
    return f"refund_{purchase_id.hex}"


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
    await lock_billing(session, purchase.organization_id)
    end = await addon_until(session, purchase.organization_id, code)
    start = end if end is not None and end > now else now
    purchase.starts_at = start
    purchase.ends_at = start + timedelta(days=purchase.days or 30)
