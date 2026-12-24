"""/admin: the platform admin's screens (the vkata operator, PLATFORM_ADMIN_EMAILS).

Not a tenant role: the admin need not belong to any business. Each per-business action enters
that business's tenant context (`set_tenant`) first, so Row Level Security still applies and
every change is written to that business's audit log with the admin as the actor.

- GET   /admin/summary                         counts + platform settings
- GET   /admin/orgs                            every business: plan, credits, KYC, numbers
- GET   /admin/orgs/{id}                       one business: compliance profile, numbers, owner
- PATCH /admin/orgs/{id}/compliance            approve / reject KYC and the A2P declaration
- POST  /admin/orgs/{id}/plan                  put the business on a plan
- POST  /admin/orgs/{id}/credits               give free credits (this billing period)
- POST  /admin/orgs/{id}/numbers               add a calling number to the business
- PATCH /admin/orgs/{id}/numbers/{number_id}   approve DLT header, switch on/off, label
- DELETE /admin/orgs/{id}/numbers/{number_id}  unlink the number (frees it for another business)
- GET   /admin/numbers                         every calling number, with its business
- GET   /admin/plans  POST /admin/plans  PATCH /admin/plans/{code}
- GET   /admin/credit-packs  PUT /admin/credit-packs
- GET   /admin/addons  PUT /admin/addons/{code}    add-on price and length
- POST  /admin/orgs/{id}/addons                give a business add-on days for free
- GET   /admin/providers  PUT /admin/providers     the models that run every business's calls
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import delete, func, select

from app.api.deps import EmailDep, OrgContext, PlatformAdmin, SessionDep, SettingsDep
from app.core.errors import AppError
from app.database.tenant import set_tenant
from app.modules.agents.catalog import model_options
from app.modules.agents.config import Providers
from app.modules.agents.platform import platform_providers, save_platform_providers
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.auth.models import User
from app.modules.billing import razorpay
from app.modules.billing import service as billing
from app.modules.billing.models import (
    CreditPack,
    CreditPurchase,
    Plan,
    Subscription,
)
from app.modules.billing.provider import billing_provider
from app.modules.compliance import service as compliance
from app.modules.compliance.models import OrgComplianceProfile, PhoneNumber
from app.modules.compliance.schemas import NumberCreate, NumberOut, NumberUpdate, ProfileOut
from app.modules.members.models import OrganizationMember
from app.modules.members.roles import Role
from app.modules.organizations.models import Organization
from app.modules.platform_admin.emails import header_news, kyc_news, tell_owners

router = APIRouter(prefix="/admin", tags=["platform-admin"])

Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{2,20}$")]


# ---- shapes ----


class OrgRow(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    owner_email: str | None
    plan_code: str
    plan_name: str
    credits_used: float
    credits_limit: int
    agents: int
    agents_limit: int
    agents_limit_own: int | None  # set for this business; None = the plan's
    paid_until: datetime | None  # a bought plan ends then
    kyc_status: str
    a2p_declaration_status: str
    numbers: int
    numbers_waiting: int
    members: int
    inbound_until: datetime | None = None  # the incoming-calls add-on is paid until


class RefundOut(BaseModel):
    """A purchase that was paid back, in part or in full."""

    id: uuid.UUID
    kind: str  # "credits", "plan" or "addon_<code>"
    pack: str
    credits: int
    credits_taken_back: int
    amount_paise: int
    refunded_paise: int
    refunded_at: datetime
    payment_id: str | None


class OrgDetail(BaseModel):
    org: OrgRow
    profile: ProfileOut
    numbers: list[NumberOut]
    refunds: list[RefundOut]


class AdminNumber(NumberOut):
    organization_id: uuid.UUID
    organization_name: str


class Summary(BaseModel):
    businesses: int
    users: int
    kyc_waiting: int
    numbers: int
    numbers_waiting: int
    platform: dict[str, object]


SAY_WHY = "Say why it is rejected. The business reads this."
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kyc_status: Literal["not_started", "submitted", "approved", "rejected"] | None = None
    a2p_declaration_status: Literal["not_declared", "confirmed"] | None = None
    reason: Reason | None = None  # why the documents are rejected; the business reads it

    @model_validator(mode="after")
    def _say_why(self) -> ReviewIn:
        if self.kyc_status == "rejected" and self.reason is None:
            raise ValueError(SAY_WHY)
        return self


class NumberReview(NumberUpdate):
    reason: Reason | None = None  # why the number is rejected; the business reads it

    @model_validator(mode="after")
    def _say_why(self) -> NumberReview:
        if self.dlt_header_status == "rejected" and self.reason is None:
            raise ValueError(SAY_WHY)
        return self


class PlanSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code


class CreditGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credits: int = Field(gt=0, le=1_000_000)
    note: str = Field(default="", max_length=120)


class CreditsSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credits_left: int = Field(ge=0, le=1_000_000)
    note: str = Field(default="", max_length=120)


class AdminPlan(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    name: str
    minutes_per_month: int
    max_concurrent_calls: int
    max_agents: int
    max_seats: int
    price_inr_month: Decimal
    active: bool
    businesses: int = 0


class PlanFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    minutes_per_month: int | None = Field(default=None, ge=0, le=10_000_000)
    max_concurrent_calls: int | None = Field(default=None, ge=1, le=10_000)
    max_agents: int | None = Field(default=None, ge=1, le=10_000)
    max_seats: int | None = Field(default=None, ge=1, le=10_000)
    price_inr_month: Decimal | None = Field(default=None, ge=0, le=10_000_000, decimal_places=2)
    active: bool | None = None


class PlanNew(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    name: str = Field(min_length=1, max_length=80)
    minutes_per_month: int = Field(ge=0, le=10_000_000)
    max_concurrent_calls: int = Field(ge=1, le=10_000)
    max_agents: int = Field(ge=1, le=10_000)
    max_seats: int = Field(ge=1, le=10_000)
    price_inr_month: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)
    active: bool = True


class PackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    credits: int = Field(gt=0, le=1_000_000)
    rupees: int = Field(gt=0, le=10_000_000)


class PacksIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    packs: list[PackIn] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _unique(self) -> PacksIn:
        codes = [p.code for p in self.packs]
        if len(set(codes)) != len(codes):
            raise ValueError("Each pack needs its own code")
        return self


class PacksOut(BaseModel):
    packs: list[PackIn]
    saved: bool  # False = still the CREDIT_PACKS setting


# ---- helpers ----


async def _enter(session: SessionDep, admin: User, org_id: uuid.UUID) -> OrgContext:
    """Switch to the business's tenant context and act there as the admin."""
    if await session.get(Organization, org_id) is None:
        raise AppError("org_not_found", "Organization not found", 404)
    await set_tenant(session, org_id=org_id)
    return OrgContext(
        user=admin, organization_id=org_id, member_id=uuid.UUID(int=0), role=Role.OWNER
    )


async def _row(session: SessionDep, org: Organization) -> OrgRow:
    """One business's line (the caller has entered its tenant context)."""
    st = await billing.plan_state(session, org.id)
    used = await billing.minutes_used(session, org.id, st.period_start, st.period_end)
    profile = await session.get(OrgComplianceProfile, org.id)
    owner = await session.scalar(
        select(User.email)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.role == Role.OWNER.value,
        )
        .limit(1)
    )
    members = await session.scalar(
        select(func.count()).where(OrganizationMember.organization_id == org.id)
    )
    numbers = (
        (
            await session.execute(
                select(PhoneNumber.dlt_header_status).where(PhoneNumber.organization_id == org.id)
            )
        )
        .scalars()
        .all()
    )
    return OrgRow(
        id=org.id,
        name=org.name,
        slug=org.slug,
        created_at=org.created_at,
        owner_email=owner,
        plan_code=st.plan.code,
        plan_name=st.plan.name,
        credits_used=float(used),
        credits_limit=await billing.period_allowance(session, org.id, st),
        agents=await billing.agents_count(session, org.id),
        agents_limit=await billing.agent_limit(session, org.id, st.plan),
        agents_limit_own=org.max_agents,
        paid_until=st.subscription.paid_until if st.subscription else None,
        kyc_status=profile.kyc_status if profile else "not_started",
        a2p_declaration_status=profile.a2p_declaration_status if profile else "not_declared",
        numbers=len(numbers),
        numbers_waiting=sum(1 for h in numbers if h == "pending"),
        members=int(members or 0),
        inbound_until=await billing.addon_until(session, org.id, "inbound"),
    )


async def _row_in(session: SessionDep, org: Organization) -> OrgRow:
    await set_tenant(session, org_id=org.id)
    return await _row(session, org)


async def _orgs(session: SessionDep) -> list[Organization]:
    return list(
        (await session.execute(select(Organization).order_by(Organization.created_at.desc())))
        .scalars()
        .all()
    )


def _platform(settings: SettingsDep) -> dict[str, object]:
    """The platform-wide rules, read-only here (they are environment keys)."""
    return {
        "calling_window": (
            f"{settings.calling_window_start:%H:%M}-{settings.calling_window_end:%H:%M}"
        ),
        "consent_days_promotional": settings.consent_validity_promotional_days,
        "consent_days_service": settings.consent_validity_service_days,
        "consent_minutes_transactional": settings.consent_validity_transactional_minutes,
        "dnd_mode": settings.dnd_mode,
        "allow_landline_commercial": settings.allow_landline_commercial,
        "telephony_provider": settings.telephony_provider,
        "payments_on": razorpay.enabled(settings),
        "self_serve_plans": settings.billing_self_serve_plans,
        "instant_page_credits": settings.instant_page_credits,
    }


# ---- overview ----


@router.get("/summary", response_model=Summary)
async def summary(_: PlatformAdmin, session: SessionDep, settings: SettingsDep) -> Summary:
    rows = [await _row_in(session, o) for o in await _orgs(session)]
    return Summary(
        businesses=len(rows),
        users=int(await session.scalar(select(func.count()).select_from(User)) or 0),
        kyc_waiting=sum(1 for r in rows if r.kyc_status == "submitted"),
        numbers=sum(r.numbers for r in rows),
        numbers_waiting=sum(r.numbers_waiting for r in rows),
        platform=_platform(settings),
    )


@router.get("/orgs", response_model=list[OrgRow])
async def list_orgs(_: PlatformAdmin, session: SessionDep) -> list[OrgRow]:
    return [await _row_in(session, o) for o in await _orgs(session)]


@router.get("/orgs/{org_id}", response_model=OrgDetail)
async def get_org(org_id: uuid.UUID, admin: PlatformAdmin, session: SessionDep) -> OrgDetail:
    await _enter(session, admin, org_id)
    org = await session.get(Organization, org_id)
    assert org is not None  # noqa: S101  (checked in _enter)
    profile = await session.get(OrgComplianceProfile, org_id)
    numbers = (
        await session.execute(
            select(PhoneNumber)
            .where(PhoneNumber.organization_id == org_id)
            .order_by(PhoneNumber.created_at)
        )
    ).scalars()
    refunded = (
        await session.scalars(
            select(CreditPurchase)
            .where(CreditPurchase.organization_id == org_id, CreditPurchase.refunded_paise > 0)
            .order_by(CreditPurchase.refunded_at.desc())
            .limit(50)
        )
    ).all()
    refs = [billing.refund_ref(p.id) for p in refunded]
    taken = {
        ref: -credits
        for ref, credits in await session.execute(
            select(CreditPurchase.provider_order_id, CreditPurchase.credits).where(
                CreditPurchase.organization_id == org_id,
                CreditPurchase.provider_order_id.in_(refs),
            )
        )
    }
    return OrgDetail(
        refunds=[
            RefundOut(
                id=p.id,
                kind=p.kind,
                pack=p.pack,
                credits=p.credits,
                credits_taken_back=taken.get(billing.refund_ref(p.id), 0),
                amount_paise=p.amount_paise,
                refunded_paise=p.refunded_paise,
                refunded_at=p.refunded_at or p.created_at,
                payment_id=p.provider_payment_id,
            )
            for p in refunded
        ],
        org=await _row(session, org),
        profile=ProfileOut.model_validate(profile) if profile else ProfileOut(),
        numbers=[compliance.number_out(n) for n in numbers],
    )


# ---- compliance ----


async def _saved[T](session: SessionDep, row: T) -> T:
    await session.commit()
    await session.refresh(row)
    return row


@router.patch("/orgs/{org_id}/compliance", response_model=ProfileOut)
async def review_compliance(
    org_id: uuid.UUID,
    body: ReviewIn,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    sender: EmailDep,
    request: Request,
) -> ProfileOut:
    await _enter(session, admin, org_id)
    changes = body.model_dump(exclude_none=True, exclude={"reason"})
    row = (
        await session.execute(
            select(OrgComplianceProfile)
            .where(OrgComplianceProfile.organization_id == org_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        row = OrgComplianceProfile(
            organization_id=org_id, kyc_status="not_started", a2p_declaration_status="not_declared"
        )
        session.add(row)
    before = {k: getattr(row, k) for k in changes}
    for key, value in changes.items():
        setattr(row, key, value)
    if changes.get("a2p_declaration_status") == "confirmed" and row.a2p_declared_at is None:
        row.a2p_declared_at = datetime.now(UTC).date()
    if row.kyc_status != "rejected":
        row.kyc_reject_reason = None
    elif body.reason is not None:
        row.kyc_reject_reason = changes["reason"] = body.reason
    if changes.get("kyc_status") in ("approved", "rejected"):
        row.admins_told_at = None  # answered: documents sent after this are told again
    row.updated_by = admin.id
    record(
        session,
        action=actions.PLATFORM_COMPLIANCE_REVIEWED,
        entity_type="org_compliance_profile",
        entity_id=org_id,
        organization_id=org_id,
        actor_user_id=admin.id,
        before=before,
        after=changes,
        request=request,
    )
    news = kyc_news(before.get("kyc_status"), changes.get("kyc_status"), row.kyc_reject_reason)
    out = ProfileOut.model_validate(await _saved(session, row))
    await tell_owners(session, sender, settings, org_id, news)
    return out


@router.post("/orgs/{org_id}/numbers", response_model=NumberOut, status_code=201)
async def add_number(
    org_id: uuid.UUID,
    body: NumberCreate,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    sender: EmailDep,
    request: Request,
) -> NumberOut:
    ctx = await _enter(session, admin, org_id)
    row = await compliance.create_number(
        session, ctx, body, settings, request, reviewed_by_platform=False
    )
    out = compliance.number_out(await _saved(session, row))
    news = header_news(row.e164, None, row.dlt_header_status)
    await tell_owners(session, sender, settings, org_id, news)
    return out


@router.patch("/orgs/{org_id}/numbers/{number_id}", response_model=NumberOut)
async def edit_number(
    org_id: uuid.UUID,
    number_id: uuid.UUID,
    body: NumberReview,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    sender: EmailDep,
    request: Request,
) -> NumberOut:
    ctx = await _enter(session, admin, org_id)
    row = await compliance.get_number(session, ctx, number_id, lock=True)
    before = row.dlt_header_status
    change = NumberUpdate(**body.model_dump(exclude={"reason"}))
    await compliance.update_number(session, ctx, row, change, request, reviewed_by_platform=False)
    if row.dlt_header_status == "rejected" and body.reason is not None:
        row.reject_reason = body.reason
    out = compliance.number_out(await _saved(session, row))
    news = header_news(row.e164, before, row.dlt_header_status, row.reject_reason)
    await tell_owners(session, sender, settings, org_id, news)
    return out


@router.delete("/orgs/{org_id}/numbers/{number_id}", status_code=204)
async def remove_number(
    org_id: uuid.UUID,
    number_id: uuid.UUID,
    admin: PlatformAdmin,
    session: SessionDep,
    request: Request,
) -> Response:
    ctx = await _enter(session, admin, org_id)
    row = await compliance.get_number(session, ctx, number_id, lock=True)
    await compliance.remove_number(session, ctx, row, request)
    await session.commit()
    return Response(status_code=204)


@router.get("/numbers", response_model=list[AdminNumber])
async def all_numbers(_: PlatformAdmin, session: SessionDep) -> list[AdminNumber]:
    out: list[AdminNumber] = []
    for org in await _orgs(session):
        await set_tenant(session, org_id=org.id)
        rows = (
            await session.execute(
                select(PhoneNumber)
                .where(PhoneNumber.organization_id == org.id)
                .order_by(PhoneNumber.created_at)
            )
        ).scalars()
        out.extend(
            AdminNumber(
                **compliance.number_out(r).model_dump(),
                organization_id=org.id,
                organization_name=org.name,
            )
            for r in rows
        )
    return out


# ---- plans and credits for one business ----


@router.post("/orgs/{org_id}/plan", response_model=OrgRow)
async def set_plan(
    org_id: uuid.UUID,
    body: PlanSet,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> OrgRow:
    await _enter(session, admin, org_id)
    now = datetime.now(UTC)
    plan = await billing.plan_by_code(session, body.code)
    await billing.lock_billing(session, org_id)
    st = await billing.plan_state(session, org_id, now)
    sub = st.subscription or await billing.create_subscription(session, org_id, now)
    before = st.plan.code
    if plan.code != before and plan.price_inr_month > 0:
        await billing.fresh_month(session, org_id, st, sub, now)
    await billing_provider(settings).change_plan(sub, plan, now)
    record(
        session,
        action=actions.PLATFORM_PLAN_SET,
        entity_type="subscription",
        entity_id=sub.id,
        organization_id=org_id,
        actor_user_id=admin.id,
        before={"plan": before},
        after={"plan": plan.code},
        request=request,
    )
    await session.commit()
    org = await session.get(Organization, org_id)
    assert org is not None  # noqa: S101
    return await _row(session, org)


class AgentLimitIn(BaseModel):
    max_agents: int | None = Field(default=None, ge=0, le=10_000)  # None = the plan's limit


@router.put("/orgs/{org_id}/agent-limit", response_model=OrgRow)
async def set_agent_limit(
    org_id: uuid.UUID,
    body: AgentLimitIn,
    admin: PlatformAdmin,
    session: SessionDep,
    request: Request,
) -> OrgRow:
    """This business's own agent limit, above or below its plan's. Existing agents stay."""
    await _enter(session, admin, org_id)
    org = await session.get(Organization, org_id)
    assert org is not None  # noqa: S101  (checked in _enter)
    before, org.max_agents = org.max_agents, body.max_agents
    record(
        session,
        action=actions.PLATFORM_AGENT_LIMIT_SET,
        entity_type="organization",
        entity_id=org_id,
        organization_id=org_id,
        actor_user_id=admin.id,
        before={"max_agents": before},
        after={"max_agents": body.max_agents},
        request=request,
    )
    await session.commit()
    return await _row(session, org)


@router.post("/orgs/{org_id}/credits", response_model=OrgRow)
async def grant_credits(
    org_id: uuid.UUID,
    body: CreditGrant,
    admin: PlatformAdmin,
    session: SessionDep,
    request: Request,
) -> OrgRow:
    await _enter(session, admin, org_id)
    now = datetime.now(UTC)
    grant = CreditPurchase(
        organization_id=org_id,
        user_id=admin.id,
        pack="admin_grant",
        credits=body.credits,
        amount_paise=0,
        currency="INR",
        provider_order_id=f"grant_{uuid.uuid4().hex}",
        status="paid",
        paid_at=now,
    )
    session.add(grant)
    await session.flush()
    record(
        session,
        action=actions.PLATFORM_CREDITS_GRANTED,
        entity_type="credit_purchase",
        entity_id=grant.id,
        organization_id=org_id,
        actor_user_id=admin.id,
        after={"credits": body.credits, "note": body.note.strip()},
        request=request,
    )
    await session.commit()
    org = await session.get(Organization, org_id)
    assert org is not None  # noqa: S101
    return await _row(session, org)


@router.put("/orgs/{org_id}/credits", response_model=OrgRow)
async def set_credits(
    org_id: uuid.UUID,
    body: CreditsSet,
    admin: PlatformAdmin,
    session: SessionDep,
    request: Request,
) -> OrgRow:
    """Set what one business has left now, up or down. Saved as the difference, in whole credits:
    a part of a credit may stay on top, but 0 always leaves nothing."""
    await _enter(session, admin, org_id)
    # One change at a time, so two clicks don't add the difference twice.
    org = await session.get(Organization, org_id, with_for_update=True)
    assert org is not None  # noqa: S101  (checked in _enter)
    now = datetime.now(UTC)
    before = await billing.credits_left(session, org_id, now)
    gap = body.credits_left - before
    change = math.floor(gap) if body.credits_left == 0 else math.ceil(gap)
    if change:
        row = CreditPurchase(
            organization_id=org_id,
            user_id=admin.id,
            pack=billing.ADMIN_SET,
            credits=change,
            amount_paise=0,
            currency="INR",
            provider_order_id=f"set_{uuid.uuid4().hex}",
            status="paid",
            paid_at=now,
        )
        session.add(row)
        await session.flush()
        record(
            session,
            action=actions.PLATFORM_CREDITS_SET,
            entity_type="credit_purchase",
            entity_id=row.id,
            organization_id=org_id,
            actor_user_id=admin.id,
            before={"credits_left": float(before)},
            after={"credits_left": float(before + change), "note": body.note.strip()},
            request=request,
        )
        await session.commit()
    return await _row(session, org)


# ---- plans and prices ----


async def _plans(session: SessionDep) -> list[AdminPlan]:
    plans = (
        await session.execute(select(Plan).order_by(Plan.price_inr_month, Plan.code))
    ).scalars()
    out = [AdminPlan.model_validate(p) for p in plans]
    counts: dict[uuid.UUID, int] = {}
    for org in await _orgs(session):
        await set_tenant(session, org_id=org.id)
        plan_id = await session.scalar(
            select(Subscription.plan_id).where(Subscription.organization_id == org.id)
        )
        if plan_id is not None:
            counts[plan_id] = counts.get(plan_id, 0) + 1
    ids = {p.code: p.id for p in (await session.execute(select(Plan))).scalars()}
    for p in out:
        p.businesses = counts.get(ids[p.code], 0)
    return out


@router.get("/plans", response_model=list[AdminPlan])
async def list_plans(_: PlatformAdmin, session: SessionDep) -> list[AdminPlan]:
    return await _plans(session)


@router.post("/plans", response_model=AdminPlan, status_code=201)
async def create_plan(
    body: PlanNew, admin: PlatformAdmin, session: SessionDep, request: Request
) -> AdminPlan:
    if await session.scalar(select(Plan).where(Plan.code == body.code)) is not None:
        raise AppError("plan_exists", "A plan with this code already exists.", 409)
    plan = Plan(**body.model_dump())
    session.add(plan)
    await session.flush()
    record(
        session,
        action=actions.PLATFORM_PLAN_SAVED,
        entity_type="plan",
        entity_id=plan.id,
        actor_user_id=admin.id,
        after=body.model_dump(mode="json"),
        request=request,
    )
    await session.commit()
    await session.refresh(plan)
    return AdminPlan.model_validate(plan)


@router.patch("/plans/{code}", response_model=AdminPlan)
async def update_plan(
    code: str, body: PlanFields, admin: PlatformAdmin, session: SessionDep, request: Request
) -> AdminPlan:
    plan = await session.scalar(select(Plan).where(Plan.code == code).with_for_update())
    if plan is None:
        raise AppError("plan_not_found", "There is no such plan.", 404)
    changes = body.model_dump(exclude_none=True)
    if changes.get("active") is False and plan.code == billing.DEFAULT_PLAN:
        raise AppError("plan_in_use", "New businesses start on this plan; it can't be hidden.", 409)
    before = {k: getattr(plan, k) for k in changes}
    for key, value in changes.items():
        setattr(plan, key, value)
    record(
        session,
        action=actions.PLATFORM_PLAN_SAVED,
        entity_type="plan",
        entity_id=plan.id,
        actor_user_id=admin.id,
        before={k: str(v) if isinstance(v, Decimal) else v for k, v in before.items()},
        after=body.model_dump(mode="json", exclude_none=True),
        request=request,
    )
    await session.commit()
    await session.refresh(plan)
    return AdminPlan.model_validate(plan)


# ---- credit packs ----


@router.get("/credit-packs", response_model=PacksOut)
async def get_packs(_: PlatformAdmin, session: SessionDep, settings: SettingsDep) -> PacksOut:
    saved = await session.scalar(select(func.count()).select_from(CreditPack))
    packs = await razorpay.packs(session, settings)
    return PacksOut(
        packs=[PackIn(code=p.code, credits=p.credits, rupees=p.rupees) for p in packs],
        saved=bool(saved),
    )


@router.put("/credit-packs", response_model=PacksOut)
async def save_packs(
    body: PacksIn,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> PacksOut:
    await session.execute(delete(CreditPack))
    for i, p in enumerate(body.packs):
        session.add(CreditPack(code=p.code, credits=p.credits, rupees=p.rupees, position=i))
    record(
        session,
        action=actions.PLATFORM_PACKS_SAVED,
        entity_type="credit_packs",
        actor_user_id=admin.id,
        after={"packs": [p.model_dump() for p in body.packs]},
        request=request,
    )
    await session.commit()
    return await get_packs(admin, session, settings)


# ---- providers ----


class ProvidersOut(BaseModel):
    chosen: Providers
    options: dict[str, list[dict[str, str]]]


@router.get("/providers", response_model=ProvidersOut)
async def get_providers(_: PlatformAdmin, session: SessionDep) -> ProvidersOut:
    return ProvidersOut(chosen=await platform_providers(session), options=model_options())


@router.put("/providers", response_model=ProvidersOut)
async def put_providers(
    body: Providers,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> ProvidersOut:
    """For every agent of every business, from the next call on."""
    keys = {"anthropic": settings.anthropic_api_key, "openai": settings.openai_api_key}
    key = keys.get(body.llm.provider)
    if key is not None and not key.get_secret_value():
        raise AppError(
            "provider_key_missing",
            f"Add {body.llm.provider.upper()}_API_KEY to the server's .env first. "
            "Without it every call would fail.",
            422,
        )
    before = await platform_providers(session)
    await save_platform_providers(session, body)
    record(
        session,
        action=actions.PLATFORM_PROVIDERS_SAVED,
        entity_type="platform_setting",
        actor_user_id=admin.id,
        before=before.model_dump(mode="json"),
        after=body.model_dump(mode="json"),
        request=request,
    )
    await session.commit()
    return ProvidersOut(chosen=body, options=model_options())


# ---- monthly add-ons ----


class AddonPriceOut(BaseModel):
    code: str
    name: str
    rupees: int
    days: int
    required: bool


class AddonPriceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rupees: int = Field(gt=0, le=10_000_000)
    days: int = Field(gt=0, le=366)


class AddonGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    days: int = Field(gt=0, le=366)
    note: str = Field(default="", max_length=120)


@router.get("/addons", response_model=list[AddonPriceOut])
async def list_addon_prices(
    _: PlatformAdmin, session: SessionDep, settings: SettingsDep
) -> list[AddonPriceOut]:
    out = []
    for code, name in billing.ADDONS.items():
        p = await billing.addon_price(session, code)
        out.append(
            AddonPriceOut(
                code=code,
                name=name,
                rupees=p.rupees,
                days=p.days,
                required=settings.inbound_addon_required if code == "inbound" else True,
            )
        )
    return out


@router.put("/addons/{code}", response_model=AddonPriceOut)
async def save_addon_price(
    code: str,
    body: AddonPriceIn,
    admin: PlatformAdmin,
    session: SessionDep,
    settings: SettingsDep,
    request: Request,
) -> AddonPriceOut:
    price = await billing.addon_price(session, code)
    before = {"rupees": price.rupees, "days": price.days}
    price.rupees, price.days = body.rupees, body.days
    record(
        session,
        action=actions.PLATFORM_ADDON_PRICE_SAVED,
        entity_type="addon_price",
        actor_user_id=admin.id,
        before=before,
        after=body.model_dump() | {"code": code},
        request=request,
    )
    await session.commit()
    return next(a for a in await list_addon_prices(admin, session, settings) if a.code == code)


@router.post("/orgs/{org_id}/addons", response_model=OrgRow)
async def grant_addon(
    org_id: uuid.UUID, body: AddonGrant, admin: PlatformAdmin, session: SessionDep, request: Request
) -> OrgRow:
    await _enter(session, admin, org_id)
    await billing.addon_price(session, body.code)  # 404 for an unknown add-on
    now = datetime.now(UTC)
    grant = CreditPurchase(
        organization_id=org_id,
        user_id=admin.id,
        pack=body.code,
        kind=billing.addon_kind(body.code),
        credits=0,
        days=body.days,
        amount_paise=0,
        currency="INR",
        provider_order_id=f"grant_{uuid.uuid4().hex}",
        status="paid",
        paid_at=now,
    )
    await billing.start_addon_period(session, grant, now)
    session.add(grant)
    await session.flush()
    record(
        session,
        action=actions.PLATFORM_ADDON_GRANTED,
        entity_type="credit_purchase",
        entity_id=grant.id,
        organization_id=org_id,
        actor_user_id=admin.id,
        after={"addon": body.code, "days": body.days, "note": body.note.strip()},
        request=request,
    )
    await session.commit()
    org = await session.get(Organization, org_id)
    assert org is not None  # noqa: S101
    return await _row(session, org)
