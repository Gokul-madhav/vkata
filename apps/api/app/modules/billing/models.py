"""Plans, subscriptions and daily usage (Phase 9, migration 0010)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.tenant import TenantMixin

SUBSCRIPTION_STATUSES = ("trialing", "active", "past_due", "cancelled")


class Plan(UUIDPrimaryKeyMixin, Base):
    """Global (no tenant): what each plan allows. Seeded by the migration; read-only for the app."""

    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("code", name="uq_plans_code"),)

    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    minutes_per_month: Mapped[int] = mapped_column(Integer, nullable=False)
    max_concurrent_calls: Mapped[int] = mapped_column(Integer, nullable=False)
    max_agents: Mapped[int] = mapped_column(Integer, nullable=False)
    max_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    price_inr_month: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Subscription(UUIDPrimaryKeyMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        Index("uq_subscriptions_org", "organization_id", unique=True),
        CheckConstraint("status IN ('trialing','active','past_due','cancelled')", name="status"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Which billing provider owns it: "manual" now; "razorpay" later (ADR 0010).
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(String(120))
    current_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Bought with Razorpay: back to the free plan after this. NULL = no end.
    paid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # False = no free credits (the owner already had them with another business).
    free_credits: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class UsageDaily(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Per org, UTC day and metric. Rebuilt from usage_records and calls; never edited by hand."""

    __tablename__ = "usage_daily"
    __table_args__ = (
        Index(
            "uq_usage_daily_org_date_metric", "organization_id", "usage_date", "metric", unique=True
        ),
    )

    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    calls: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CreditPack(Base):
    """A credit pack on sale (global, migration 0016). No rows = the CREDIT_PACKS setting."""

    __tablename__ = "credit_packs"
    __table_args__ = (CheckConstraint("credits > 0 AND rupees > 0", name="positive"),)

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    rupees: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AddonPrice(Base):
    """Price and length of a monthly add-on (global, migration 0018), set in Vakta admin."""

    __tablename__ = "addon_prices"
    __table_args__ = (CheckConstraint("rupees > 0 AND days > 0", name="positive"),)

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    rupees: Mapped[int] = mapped_column(Integer, nullable=False)
    days: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CreditPurchase(UUIDPrimaryKeyMixin, TenantMixin, Base):
    """Credits bought with Razorpay. Paid credits add to the billing period they were paid in.
    A free grant by the platform admin is a paid purchase of 0 paise (pack "admin_grant").
    When that admin sets the credits left, the difference is a row too (pack "admin_set"): below 0
    when credits were taken away. So is a refunded pack's unused part (pack "refund")."""

    __tablename__ = "credit_purchases"
    __table_args__ = (
        CheckConstraint("status IN ('created','paid','failed')", name="status"),
        CheckConstraint(
            "amount_paise >= 0 AND ((kind = 'credits' AND (credits > 0 "
            "OR (pack IN ('admin_set','refund') AND credits < 0 AND amount_paise = 0))) "
            "OR (kind <> 'credits' AND credits = 0 AND days > 0))",
            name="positive",
        ),
        Index("ix_credit_purchases_org_paid", "organization_id", "paid_at"),
        Index("ix_credit_purchases_org_kind_ends", "organization_id", "kind", "ends_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    pack: Mapped[str] = mapped_column(String(20), nullable=False)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="INR")
    provider_order_id: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="created")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Paid back through Razorpay so far, all refunds together (migration 0024).
    refunded_paise: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # "credits", "plan" (one month of plan `pack`), or "addon_<code>" for a monthly add-on
    # (migration 0018): 0 credits, `days`
    # long, covering starts_at..ends_at once paid.
    kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default="credits")
    days: Mapped[int | None] = mapped_column(Integer)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentRoute(Base):
    """Global, ids only: provider order id -> organization and purchase (webhooks have no
    tenant until they are matched)."""

    __tablename__ = "payment_routes"

    provider_order_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    purchase_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("credit_purchases.id", ondelete="CASCADE"), nullable=False
    )
