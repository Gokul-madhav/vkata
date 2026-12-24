"""More detail for the Billing & usage page.

- GET /billing/details    viewer+: where this period's credits went (calls by type, agent and
                          campaign, other things), what was bought, and last period's total
- GET /billing/payments   admin: credits and add-ons bought, newest first

Counted live from `calls`, `usage_records` and `credit_purchases`, with the same rules as the
credit limit (service.minutes_used), so the parts add up to the used credits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import case, func, select

from app.api.deps import Admin, SessionDep, Viewer
from app.modules.agents.models import Agent, AgentVersion
from app.modules.auth.models import User
from app.modules.billing import service
from app.modules.billing.models import CreditPurchase
from app.modules.calls.models import Call
from app.modules.campaigns.models import Campaign
from app.modules.conversations.models import UsageRecord

router = APIRouter(prefix="/billing", tags=["billing"])


class Share(BaseModel):
    """Credits one thing used. `key` is an id, a call type or a source."""

    key: str
    name: str | None = None
    credits: float
    calls: int = 0


class DetailsOut(BaseModel):
    plan_credits: int
    bought_credits: int
    used_credits: float
    previous_used: float
    first_use_at: datetime | None
    by_type: list[Share]  # campaign, single (no campaign), incoming
    by_agent: list[Share]
    by_campaign: list[Share]
    other: list[Share]  # not calls: building a lead page, ...


class PaymentOut(BaseModel):
    id: uuid.UUID
    kind: str  # "credits", "plan" or "addon_<code>"
    pack: str  # the credit pack, plan or add-on code
    status: str  # created (not finished), paid, failed
    credits: int
    amount_paise: int
    currency: str
    free: bool  # given by Vakta, nothing paid
    refunded: bool  # paid back in full
    at: datetime
    payment_id: str | None
    bought_by: str | None
    starts_at: datetime | None
    ends_at: datetime | None


class PaymentsOut(BaseModel):
    items: list[PaymentOut]
    total: int
    page: int
    page_size: int


def _credits(seconds: Any) -> float:
    return round(int(seconds or 0) / 60, 3)


@router.get("/details", response_model=DetailsOut)
async def billing_details(ctx: Viewer, session: SessionDep) -> DetailsOut:
    org = ctx.organization_id
    st = await service.plan_state(session, org)
    start, end = st.period_start, st.period_end
    seconds = func.coalesce(func.sum(service.billed_seconds()), 0)
    mine = (
        Call.organization_id == org,
        Call.ended_at >= start,
        Call.ended_at < end,
        service.billed_seconds() > 0,
    )
    kind = case(
        (Call.direction == "inbound", "incoming"),
        (Call.campaign_id.is_not(None), "campaign"),
        else_="single",
    )
    types = await session.execute(
        select(kind, seconds, func.count()).where(*mine).group_by(kind).order_by(seconds.desc())
    )
    agents = await session.execute(
        select(Agent.id, Agent.name, seconds, func.count())
        .select_from(Call)
        .join(AgentVersion, AgentVersion.id == Call.agent_version_id)
        .join(Agent, Agent.id == AgentVersion.agent_id)
        .where(*mine)
        .group_by(Agent.id, Agent.name)
        .order_by(seconds.desc())
    )
    campaigns = await session.execute(
        select(Campaign.id, Campaign.name, seconds, func.count())
        .select_from(Call)
        .join(Campaign, Campaign.id == Call.campaign_id)
        .where(*mine)
        .group_by(Campaign.id, Campaign.name)
        .order_by(seconds.desc())
    )
    spent = func.sum(UsageRecord.quantity)
    other = await session.execute(
        select(UsageRecord.source, spent)
        .where(
            UsageRecord.organization_id == org,
            UsageRecord.metric == service.CREDITS_SPENT,
            UsageRecord.created_at >= start,
            UsageRecord.created_at < end,
        )
        .group_by(UsageRecord.source)
        .order_by(spent.desc())
    )
    first_call = await session.scalar(select(func.min(Call.ended_at)).where(*mine))
    first_other = await session.scalar(
        select(func.min(UsageRecord.created_at)).where(
            UsageRecord.organization_id == org,
            UsageRecord.metric == service.CREDITS_SPENT,
            UsageRecord.created_at >= start,
            UsageRecord.created_at < end,
        )
    )
    previous = service.month_start(start - timedelta(days=1))
    return DetailsOut(
        plan_credits=st.plan_credits,
        bought_credits=await service.bought_credits(session, org, start, end),
        used_credits=float(await service.minutes_used(session, org, start, end)),
        previous_used=float(await service.minutes_used(session, org, previous, start)),
        first_use_at=min((x for x in (first_call, first_other) if x), default=None),
        by_type=[Share(key=k, credits=_credits(s), calls=n) for k, s, n in types],
        by_agent=[Share(key=str(i), name=m, credits=_credits(s), calls=n) for i, m, s, n in agents],
        by_campaign=[
            Share(key=str(i), name=m, credits=_credits(s), calls=n) for i, m, s, n in campaigns
        ],
        other=[Share(key=source, credits=float(q)) for source, q in other],
    )


@router.get("/payments", response_model=PaymentsOut)
async def payments(
    ctx: Admin,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaymentsOut:
    mine = CreditPurchase.organization_id == ctx.organization_id
    # An order nobody paid is kept for a day (the payment may still arrive), then left out.
    shown = (CreditPurchase.status != "created") | (
        CreditPurchase.created_at > datetime.now(UTC) - timedelta(days=1)
    )
    at = func.coalesce(CreditPurchase.paid_at, CreditPurchase.created_at)
    total = await session.scalar(select(func.count(CreditPurchase.id)).where(mine, shown))
    rows = await session.execute(
        select(CreditPurchase, at, User.full_name)
        .outerjoin(User, User.id == CreditPurchase.user_id)
        .where(mine, shown)
        .order_by(at.desc(), CreditPurchase.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return PaymentsOut(
        items=[
            PaymentOut(
                id=p.id,
                kind=p.kind,
                pack=p.pack,
                status=p.status,
                credits=p.credits,
                amount_paise=p.amount_paise,
                currency=p.currency,
                free=p.status == "paid" and p.amount_paise == 0,
                refunded=0 < p.amount_paise <= p.refunded_paise,
                at=when,
                payment_id=p.provider_payment_id,
                # A free grant was made by Vakta's own staff: not a name for the customer.
                bought_by=None if p.amount_paise == 0 else name,
                starts_at=p.starts_at,
                ends_at=p.ends_at,
            )
            for p, when, name in rows
        ],
        total=int(total or 0),
        page=page,
        page_size=page_size,
    )
