"""Billing provider interface (Phase 9, ADR 0010).

The app talks to billing only through `BillingProvider`. Today there is one implementation,
`ManualBillingProvider`: plans are changed by the owner (dev/pilot, when
BILLING_SELF_SERVE_PLANS is on) or by an operator, nothing is charged and there are no invoices.
Razorpay will be a second implementation, built after checking its current API docs and with
the owner's approval: subscriptions, signature-verified webhooks, invoice history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from app.core.settings import ApiSettings
from app.modules.billing.models import Plan, Subscription


@dataclass(frozen=True)
class Invoice:
    id: str
    issued_at: datetime
    amount: Decimal
    currency: str
    status: str
    url: str | None


class BillingProvider(Protocol):
    name: str
    #: Whether the owner can change plan from the web app.
    self_serve: bool

    async def change_plan(self, sub: Subscription, plan: Plan, now: datetime) -> None:
        """Move the subscription to `plan` (a real provider starts a checkout or a proration)."""
        ...

    async def invoices(self, sub: Subscription) -> list[Invoice]: ...

    def verify_webhook(self, body: bytes, signature: str) -> bool:
        """Check the provider's webhook signature (constant-time). False when unsupported."""
        ...


class ManualBillingProvider:
    name = "manual"

    def __init__(self, *, self_serve: bool) -> None:
        self.self_serve = self_serve

    async def change_plan(self, sub: Subscription, plan: Plan, now: datetime) -> None:
        sub.plan_id = plan.id
        sub.status = "trialing" if plan.price_inr_month == 0 else "active"
        sub.cancel_at_period_end = False
        sub.paid_until = None  # given, not bought: no end
        sub.updated_at = now

    async def invoices(self, sub: Subscription) -> list[Invoice]:
        return []

    def verify_webhook(self, body: bytes, signature: str) -> bool:
        return False


def billing_provider(settings: ApiSettings) -> BillingProvider:
    return ManualBillingProvider(self_serve=settings.billing_self_serve_plans)
