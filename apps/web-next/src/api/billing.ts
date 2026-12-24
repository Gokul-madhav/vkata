import { apiRequest } from "./client";

/** Shapes of apps/api/app/modules/billing/router.py (Phase 9). */

export interface Plan {
  code: string;
  name: string;
  minutes_per_month: number;
  max_concurrent_calls: number;
  max_agents: number;
  max_seats: number;
  price_inr_month: string;
}

export interface Meter {
  used: number;
  limit: number;
}

export interface MetricUsage {
  metric: string;
  unit: string;
  quantity: string;
  calls: number;
}

export interface Billing {
  plan: Plan;
  status: "trialing" | "active" | "past_due" | "cancelled";
  provider: string;
  self_serve: boolean;
  period_start: string;
  period_end: string;
  /** A plan bought with Razorpay ends then (null = no end). */
  paid_until: string | null;
  payments_enabled: boolean;
  minutes: Meter;
  concurrent_calls: Meter;
  agents: Meter;
  seats: Meter;
  blocked: string | null;
  blocked_message: string | null;
  usage: MetricUsage[];
  daily_minutes: { day: string; minutes: number }[];
  aggregated_at: string | null;
}

export interface Invoice {
  id: string;
  issued_at: string;
  amount: string;
  currency: string;
  status: string;
  url: string | null;
}

export const getBilling = () => apiRequest<Billing>("GET", "/api/v1/billing");
export const listPlans = () => apiRequest<Plan[]>("GET", "/api/v1/billing/plans");
export const changePlan = (code: string) => apiRequest<Plan>("POST", "/api/v1/billing/plan", { body: { code } });
/** One month of a plan; then verifyCreditPayment, as for credits. */
export const orderPlan = (code: string) => apiRequest<CreditOrder>("POST", "/api/v1/billing/plan/order", { body: { code } });
export const refreshUsage = () => apiRequest<Billing>("POST", "/api/v1/billing/usage/refresh");
export const listInvoices = () => apiRequest<Invoice[]>("GET", "/api/v1/billing/invoices");

/** Buying credits with Razorpay (billing/payments_router.py). */
export interface CreditPack {
  code: string;
  credits: number;
  rupees: number;
}
export interface CreditPacks {
  enabled: boolean;
  key_id: string;
  packs: CreditPack[];
}
export interface CreditOrder {
  order_id: string;
  key_id: string;
  amount_paise: number;
  currency: string;
  credits: number;
  name: string;
}
export interface RazorpayResult {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}
export const listCreditPacks = () => apiRequest<CreditPacks>("GET", "/api/v1/billing/credits/packs");
export const createCreditOrder = (pack: string) => apiRequest<CreditOrder>("POST", "/api/v1/billing/credits/order", { body: { pack } });
export const verifyCreditPayment = (r: RazorpayResult) =>
  apiRequest<{ status: string; credits: number; kind: string; ends_at: string | null }>("POST", "/api/v1/billing/credits/verify", { body: r });

/** Monthly add-ons (payments_router.py): first one is "inbound" (incoming calls). */
export interface Addon {
  code: string;
  name: string;
  rupees: number;
  days: number;
  /** False = free for everyone on this server. */
  required: boolean;
  active: boolean;
  active_until: string | null;
  payments_enabled: boolean;
  key_id: string;
}
export const listAddons = () => apiRequest<Addon[]>("GET", "/api/v1/billing/addons");
export const orderAddon = (code: string) => apiRequest<CreditOrder>("POST", "/api/v1/billing/addons/order", { body: { code } });

/** Where this period's credits went (billing/details.py). The parts add up to used_credits. */
export interface Share {
  key: string;
  name: string | null;
  credits: number;
  calls: number;
}
export interface BillingDetails {
  plan_credits: number;
  bought_credits: number;
  used_credits: number;
  previous_used: number;
  /** The first call or other use in this period. */
  first_use_at?: string | null;
  by_type: Share[];
  by_agent: Share[];
  by_campaign: Share[];
  other: Share[];
}
export interface Payment {
  id: string;
  kind: string;
  pack: string;
  status: "created" | "paid" | "failed";
  credits: number;
  amount_paise: number;
  currency: string;
  free: boolean;
  /** Paid back in full. */
  refunded: boolean;
  at: string;
  payment_id: string | null;
  bought_by: string | null;
  starts_at: string | null;
  ends_at: string | null;
}
export const getBillingDetails = () => apiRequest<BillingDetails>("GET", "/api/v1/billing/details");
export const listPayments = (page: number) =>
  apiRequest<{ items: Payment[]; total: number; page: number; page_size: number }>("GET", `/api/v1/billing/payments?page=${page}`);
