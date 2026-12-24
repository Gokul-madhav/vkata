"""Buying credits with Razorpay.

GET  /billing/credits/packs    the packs, and whether payments are switched on (public key id)
POST /billing/credits/order    an order for a pack (admins and owners)
POST /billing/credits/verify   the browser's checkout result: signature checked, credits added
POST /billing/razorpay/webhook Razorpay's `order.paid` / `payment.captured` / `refund.processed`
                               (signature checked)
GET  /billing/addons           monthly add-ons (incoming calls): price, paid until
POST /billing/addons/order     an order for one add-on period (admins and owners); paid through
                               the same /credits/verify and webhook
POST /billing/plan/order       one month of a plan (admins and owners), paid the same way

Marking paid is idempotent (one purchase per Razorpay order), so the browser and the webhook
can both arrive. A pack refunded in full loses its unused credits, once; a refund of a part, a
plan or an add-on is only written down, for the platform admin to decide.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, NamedTuple

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Admin, OrgContext, SessionDep, SettingsDep, Viewer
from app.core.errors import AppError
from app.core.settings import ApiSettings
from app.database.tenant import set_tenant
from app.modules.audit import actions
from app.modules.audit.service import record
from app.modules.billing import razorpay
from app.modules.billing import service as billing
from app.modules.billing.models import CreditPurchase, PaymentRoute

log = logging.getLogger(__name__)
router = APIRouter(prefix="/billing", tags=["billing"])

Id = Annotated[str, StringConstraints(max_length=40, pattern=r"^[A-Za-z0-9_]+$")]


class PackOut(BaseModel):
    code: str
    credits: int
    rupees: int


class PacksOut(BaseModel):
    enabled: bool
    key_id: str
    packs: list[PackOut]


class OrderIn(BaseModel):
    pack: Annotated[str, StringConstraints(max_length=20)]


class OrderOut(BaseModel):
    order_id: str
    key_id: str
    amount_paise: int
    currency: str
    credits: int
    name: str


class VerifyIn(BaseModel):
    razorpay_order_id: Id
    razorpay_payment_id: Id
    razorpay_signature: Annotated[str, StringConstraints(max_length=128)]


class PurchaseOut(BaseModel):
    status: str
    credits: int
    kind: str = "credits"
    ends_at: datetime | None = None  # an add-on: paid until


class AddonOut(BaseModel):
    code: str
    name: str
    rupees: int
    days: int
    required: bool  # False = free for everyone on this server
    active: bool
    active_until: datetime | None
    payments_enabled: bool
    key_id: str


class AddonOrderIn(BaseModel):
    code: Annotated[str, StringConstraints(max_length=20)]


@router.get("/credits/packs", response_model=PacksOut)
async def credit_packs(ctx: Viewer, session: SessionDep, settings: SettingsDep) -> PacksOut:
    on = razorpay.enabled(settings)
    return PacksOut(
        enabled=on,
        key_id=settings.razorpay_key_id if on else "",
        packs=[
            PackOut(code=p.code, credits=p.credits, rupees=p.rupees)
            for p in await razorpay.packs(session, settings)
        ],
    )


@router.post("/credits/order", response_model=OrderOut)
async def create_order(
    body: OrderIn, ctx: Admin, session: SessionDep, settings: SettingsDep
) -> OrderOut:
    if not razorpay.enabled(settings):
        raise AppError("payments_off", "Payments aren't set up yet. Add the Razorpay keys.", 409)
    pack = next((p for p in await razorpay.packs(session, settings) if p.code == body.pack), None)
    if pack is None:
        raise AppError("unknown_pack", "That credit pack doesn't exist.", 422)
    purchase_id = uuid.uuid4()
    order_id = await razorpay.create_order(
        settings,
        pack.paise,
        receipt=f"cr_{purchase_id.hex[:30]}",
        notes={"organization_id": str(ctx.organization_id), "purchase_id": str(purchase_id)},
    )
    session.add(
        CreditPurchase(
            id=purchase_id,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            pack=pack.code,
            credits=pack.credits,
            amount_paise=pack.paise,
            currency="INR",
            provider_order_id=order_id,
            status="created",
        )
    )
    await session.flush()
    session.add(
        PaymentRoute(
            provider_order_id=order_id, organization_id=ctx.organization_id, purchase_id=purchase_id
        )
    )
    await session.commit()
    return OrderOut(
        order_id=order_id,
        key_id=settings.razorpay_key_id,
        amount_paise=pack.paise,
        currency="INR",
        credits=pack.credits,
        name=f"{pack.credits} Vakta credits",
    )


async def _mark_paid(
    session: AsyncSession,
    purchase: CreditPurchase,
    payment_id: str,
    *,
    actor: uuid.UUID | None,
    request: Request | None,
) -> None:
    if purchase.status == "paid":
        return  # already counted (browser and webhook can both arrive)
    if 0 < purchase.amount_paise <= purchase.refunded_paise:
        return  # paid back before we heard it was paid
    now = datetime.now(UTC)
    purchase.status, purchase.provider_payment_id = "paid", payment_id
    purchase.paid_at = now
    addon = purchase.kind != "credits"
    if purchase.kind == "plan":
        await billing.start_plan_period(session, purchase, now)
    elif addon:
        await billing.start_addon_period(session, purchase, now)
    record(
        session,
        action=(
            actions.BILLING_PLAN_CHANGED
            if purchase.kind == "plan"
            else actions.BILLING_ADDON_BOUGHT
            if addon
            else actions.BILLING_CREDITS_BOUGHT
        ),
        entity_type="credit_purchase",
        entity_id=purchase.id,
        organization_id=purchase.organization_id,
        actor_user_id=actor,
        request=request,
        after={"credits": purchase.credits, "amount_paise": purchase.amount_paise}
        | (
            {"addon": purchase.kind, "code": purchase.pack, "until": purchase.ends_at.isoformat()}
            if addon and purchase.ends_at
            else {}
        ),
    )


@router.post("/credits/verify", response_model=PurchaseOut)
async def verify(
    body: VerifyIn, ctx: Admin, session: SessionDep, settings: SettingsDep, request: Request
) -> PurchaseOut:
    purchase = (
        await session.execute(
            select(CreditPurchase)
            .where(
                CreditPurchase.organization_id == ctx.organization_id,
                CreditPurchase.provider_order_id == body.razorpay_order_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if purchase is None:
        raise AppError("not_found", "No such payment.", 404)
    # Signed with our stored order id, never one the browser made up.
    if not razorpay.verify_payment(
        settings, purchase.provider_order_id, body.razorpay_payment_id, body.razorpay_signature
    ):
        raise AppError("bad_signature", "The payment couldn't be verified.", 400)
    await _mark_paid(
        session, purchase, body.razorpay_payment_id, actor=ctx.user.id, request=request
    )
    await session.commit()
    return PurchaseOut(
        status=purchase.status,
        credits=purchase.credits,
        kind=purchase.kind,
        ends_at=purchase.ends_at,
    )


def _paid_event(event: dict[str, Any]) -> tuple[str, str, int] | None:
    """(order id, payment id, amount in paise) from order.paid / payment.captured."""
    name = event.get("event")
    payload = event.get("payload") or {}
    payment = ((payload.get("payment") or {}).get("entity")) or {}
    if name == "order.paid":
        order = ((payload.get("order") or {}).get("entity")) or {}
        return (
            str(order.get("id") or ""),
            str(payment.get("id") or ""),
            int(order.get("amount_paid") or order.get("amount") or 0),
        )
    if name == "payment.captured":
        return (
            str(payment.get("order_id") or ""),
            str(payment.get("id") or ""),
            int(payment.get("amount") or 0),
        )
    return None


class _Refund(NamedTuple):
    order_id: str
    payment_id: str
    total: int  # paise paid back so far, this refund and earlier ones


def _refund_event(event: dict[str, Any]) -> _Refund | None:
    if event.get("event") != "refund.processed":  # "created" can still fail
        return None
    payload = event.get("payload") or {}
    payment = ((payload.get("payment") or {}).get("entity")) or {}
    refund = ((payload.get("refund") or {}).get("entity")) or {}
    return _Refund(
        str(payment.get("order_id") or ""),
        str(payment.get("id") or refund.get("payment_id") or ""),
        int(payment.get("amount_refunded") or refund.get("amount") or 0),
    )


async def _mark_refunded(session: AsyncSession, purchase: CreditPurchase, refund: _Refund) -> None:
    if purchase.provider_payment_id not in (None, refund.payment_id):
        log.warning("refund of another payment for %s", refund.order_id)
        return
    before = purchase.refunded_paise
    total = min(refund.total, purchase.amount_paise)
    if total <= before:
        return  # already written down (Razorpay sends an event again when in doubt)
    now = datetime.now(UTC)
    purchase.refunded_paise, purchase.refunded_at = total, now
    full = total == purchase.amount_paise
    taken = 0
    if full and purchase.kind == "credits" and purchase.status == "paid":
        taken = await billing.take_back_refunded(session, purchase, now)
    record(
        session,
        action=actions.BILLING_REFUNDED,
        entity_type="credit_purchase",
        entity_id=purchase.id,
        organization_id=purchase.organization_id,
        before={"refunded_paise": before},
        after={
            "refunded_paise": total,
            "amount_paise": purchase.amount_paise,
            "full": full,
            "kind": purchase.kind,
            "credits_taken_back": taken,
        },
    )


@router.post("/razorpay/webhook", include_in_schema=False)
async def webhook(  # noqa: PLR0911  (each early answer is a different case)
    request: Request, session: SessionDep, settings: SettingsDep
) -> Response:
    """No login: trusted only through the webhook signature."""
    body = await request.body()
    if len(body) > 200_000:
        return Response(status_code=413)
    if not razorpay.verify_webhook(settings, body, request.headers.get("x-razorpay-signature", "")):
        return Response(status_code=400)
    try:
        event = json.loads(body)
    except ValueError:
        return Response(status_code=400)
    paid = _paid_event(event) if isinstance(event, dict) else None
    refund = _refund_event(event) if isinstance(event, dict) else None
    order_id = refund.order_id if refund else paid[0] if paid else ""
    if not order_id:
        return Response(status_code=200)  # other events: acknowledged, nothing to do
    route = await session.get(PaymentRoute, order_id[:40])
    if route is None:
        return Response(status_code=200)  # not ours
    await set_tenant(session, org_id=route.organization_id)
    purchase = await session.get(CreditPurchase, route.purchase_id, with_for_update=True)
    if purchase is None:
        return Response(status_code=200)
    if refund:
        await _mark_refunded(session, purchase, refund)
    elif paid:
        _, payment_id, amount = paid
        if amount and amount != purchase.amount_paise:
            log.warning("razorpay amount mismatch for %s", order_id)
            return Response(status_code=200)
        await _mark_paid(session, purchase, payment_id[:40], actor=None, request=None)
    await session.commit()
    return Response(status_code=200)


# ---- monthly add-ons ----


@router.get("/addons", response_model=list[AddonOut])
async def list_addons(ctx: Viewer, session: SessionDep, settings: SettingsDep) -> list[AddonOut]:
    on = razorpay.enabled(settings)
    out = []
    for code, name in billing.ADDONS.items():
        price = await billing.addon_price(session, code)
        until = await billing.addon_until(session, ctx.organization_id, code)
        out.append(
            AddonOut(
                code=code,
                name=name,
                rupees=price.rupees,
                days=price.days,
                required=settings.inbound_addon_required if code == "inbound" else True,
                active=until is not None and until > datetime.now(UTC),
                active_until=until,
                payments_enabled=on,
                key_id=settings.razorpay_key_id if on else "",
            )
        )
    return out


@router.post("/addons/order", response_model=OrderOut)
async def order_addon(
    body: AddonOrderIn, ctx: Admin, session: SessionDep, settings: SettingsDep
) -> OrderOut:
    if not razorpay.enabled(settings):
        raise AppError("payments_off", "Payments aren't set up yet. Add the Razorpay keys.", 409)
    price = await billing.addon_price(session, body.code)
    return await _monthly_order(
        ctx,
        session,
        settings,
        code=body.code,
        paise=price.rupees * 100,
        days=price.days,
        kind=billing.addon_kind(body.code),
        name=f"{billing.ADDONS[body.code]} add-on, {price.days} days",
    )


async def _monthly_order(
    ctx: OrgContext,
    session: AsyncSession,
    settings: ApiSettings,
    *,
    code: str,
    paise: int,
    days: int,
    kind: str,
    name: str,
) -> OrderOut:
    """An order for something that lasts a while (an add-on, a plan), not credits."""
    purchase_id = uuid.uuid4()
    order_id = await razorpay.create_order(
        settings,
        paise,
        receipt=f"ad_{purchase_id.hex[:30]}",
        notes={"organization_id": str(ctx.organization_id), "purchase_id": str(purchase_id)},
    )
    session.add(
        CreditPurchase(
            id=purchase_id,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            pack=code,
            kind=kind,
            credits=0,
            days=days,
            amount_paise=paise,
            currency="INR",
            provider_order_id=order_id,
            status="created",
        )
    )
    await session.flush()
    session.add(
        PaymentRoute(
            provider_order_id=order_id, organization_id=ctx.organization_id, purchase_id=purchase_id
        )
    )
    await session.commit()
    return OrderOut(
        order_id=order_id,
        key_id=settings.razorpay_key_id,
        amount_paise=paise,
        currency="INR",
        credits=0,
        name=name,
    )


# ---- plans, one month at a time ----


class PlanOrderIn(BaseModel):
    code: Annotated[str, StringConstraints(max_length=20)]


@router.post("/plan/order", response_model=OrderOut)
async def order_plan(
    body: PlanOrderIn, ctx: Admin, session: SessionDep, settings: SettingsDep
) -> OrderOut:
    """One month of a plan. The plan changes only once the payment is checked."""
    if not razorpay.enabled(settings):
        raise AppError("payments_off", "Payments aren't set up yet. Add the Razorpay keys.", 409)
    plan = await billing.plan_by_code(session, body.code)
    if plan.price_inr_month <= 0:
        raise AppError("plan_is_free", "The free plan doesn't need a payment.", 422)
    st = await billing.plan_state(session, ctx.organization_id)
    if st.plan.id == plan.id and (st.subscription is None or st.subscription.paid_until is None):
        raise AppError("plan_already_active", "You are already on this plan.", 409)
    return await _monthly_order(
        ctx,
        session,
        settings,
        code=plan.code,
        paise=int(plan.price_inr_month * 100),
        days=30,
        kind="plan",
        name=f"Vakta {plan.name} plan, 1 month",
    )
