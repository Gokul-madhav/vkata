"""Billing & usage API (Phase 9).

- GET  /billing                 viewer+: plan, period, limits with what is used, usage by
                                metric this period, minutes per day
- GET  /billing/plans           viewer+: the plans
- POST /billing/plan            owner: change plan (only with a self-serve provider: today the
                                manual provider in dev/pilot)
- POST /billing/usage/refresh   admin: rebuild this period's daily usage now
- GET  /billing/invoices        admin: invoice history from the billing provider
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import Admin, Owner, SessionDep, SettingsDep, Viewer
from app.core.errors import AppError
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import razorpay, service
from app.modules.billing.models import Plan
from app.modules.billing.provider import billing_provider

router = APIRouter(tags=["billing"])


class PlanOut(BaseModel):
    code: str
    name: str
    minutes_per_month: int
    max_concurrent_calls: int
    max_agents: int
    max_seats: int
    price_inr_month: Decimal


class Meter(BaseModel):
    used: float
    limit: int


class MetricUsage(BaseModel):
    metric: str
    unit: str
    quantity: Decimal
    calls: int


class DayMinutes(BaseModel):
    day: str
    minutes: float


class BillingOut(BaseModel):
    plan: PlanOut
    status: str
    provider: str
    self_serve: bool
    period_start: datetime
    period_end: datetime
    # A bought plan ends then (None = no end); whether plans can be bought here now.
    paid_until: datetime | None
    payments_enabled: bool
    minutes: Meter
    concurrent_calls: Meter
    agents: Meter
    seats: Meter
    blocked: str | None
    blocked_message: str | None
    usage: list[MetricUsage]
    daily_minutes: list[DayMinutes]
    aggregated_at: datetime | None


class InvoiceOut(BaseModel):
    id: str
    issued_at: datetime
    amount: Decimal
    currency: str
    status: str
    url: str | None


class PlanChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str


def _plan(p: Plan) -> PlanOut:
    return PlanOut.model_validate(p, from_attributes=True)


@router.get("/billing", response_model=BillingOut)
async def get_billing(ctx: Viewer, session: SessionDep, settings: SettingsDep) -> BillingOut:
    now = datetime.now(UTC)
    org = ctx.organization_id
    st = await service.plan_state(session, org, now)
    used = await service.minutes_used(session, org, st.period_start, st.period_end)
    blocked = await service.dial_block_reason(session, org, now)
    if blocked == "credits_held":  # passes by itself when a call ends
        blocked = None
    usage = await service.period_usage(session, org, st.period_start, st.period_end)
    provider = billing_provider(settings)
    return BillingOut(
        plan=_plan(st.plan),
        status=st.subscription.status if st.subscription else "trialing",
        provider=st.subscription.provider if st.subscription else provider.name,
        self_serve=provider.self_serve,
        period_start=st.period_start,
        period_end=st.period_end,
        paid_until=st.subscription.paid_until if st.subscription else None,
        payments_enabled=razorpay.enabled(settings),
        minutes=Meter(used=float(used), limit=await service.period_allowance(session, org, st)),
        concurrent_calls=Meter(
            used=await service.live_calls(session, org), limit=st.plan.max_concurrent_calls
        ),
        agents=Meter(
            used=await service.agents_count(session, org),
            limit=await service.agent_limit(session, org, st.plan),
        ),
        seats=Meter(used=await service.seats_count(session, org, now), limit=st.plan.max_seats),
        blocked=blocked,
        blocked_message=service.BLOCK_MESSAGES.get(blocked) if blocked else None,
        usage=[
            MetricUsage(
                metric=m,
                unit=str(v["unit"]),
                quantity=Decimal(str(v["quantity"])),
                calls=int(str(v["calls"])),
            )
            for m, v in sorted(usage.items())
        ],
        daily_minutes=[
            DayMinutes(day=str(d["day"]), minutes=float(str(d["minutes"])))
            for d in await service.daily_minutes(session, org, st.period_start, st.period_end)
        ],
        aggregated_at=await service.last_aggregated(session, org),
    )


@router.get("/billing/plans", response_model=list[PlanOut])
async def list_plans(ctx: Viewer, session: SessionDep) -> list[PlanOut]:
    plans = (
        await session.execute(
            select(Plan).where(Plan.active.is_(True)).order_by(Plan.price_inr_month)
        )
    ).scalars()
    return [_plan(p) for p in plans]


@router.post("/billing/plan", response_model=PlanOut)
async def change_plan(
    body: PlanChange, ctx: Owner, session: SessionDep, settings: SettingsDep, request: Request
) -> PlanOut:
    provider = billing_provider(settings)
    if not provider.self_serve:
        raise AppError(
            "plan_change_unavailable", "Plans can't be changed here yet. Contact support.", 409
        )
    now = datetime.now(UTC)
    plan = await service.plan_by_code(session, body.code)
    st = await service.plan_state(session, ctx.organization_id, now)
    sub = st.subscription or await service.create_subscription(session, ctx.organization_id, now)
    before = st.plan.code
    await provider.change_plan(sub, plan, now)
    record(
        session,
        action=actions.BILLING_PLAN_CHANGED,
        entity_type="subscription",
        entity_id=sub.id,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        before={"plan": before},
        after={"plan": plan.code, "provider": provider.name},
        request=request,
    )
    await session.commit()
    return _plan(plan)


@router.post("/billing/usage/refresh", response_model=BillingOut)
async def refresh_usage(ctx: Admin, session: SessionDep, settings: SettingsDep) -> BillingOut:
    now = datetime.now(UTC)
    st = await service.plan_state(session, ctx.organization_id, now)
    await service.aggregate_daily(
        session,
        ctx.organization_id,
        st.period_start.date(),
        (st.period_end - timedelta(seconds=1)).date(),
    )
    await session.commit()
    return await get_billing(ctx, session, settings)


@router.get("/billing/invoices", response_model=list[InvoiceOut])
async def invoices(ctx: Admin, session: SessionDep, settings: SettingsDep) -> list[InvoiceOut]:
    st = await service.plan_state(session, ctx.organization_id)
    if st.subscription is None:
        return []
    return [
        InvoiceOut(**i.__dict__) for i in await billing_provider(settings).invoices(st.subscription)
    ]
