import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Billing, BillingDetails, Payment, Plan } from "../../api/billing";
import { json, makeMe, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 10_000 };
const plan = (code: string, name: string, agents: number, price: string): Plan => ({
  code, name, minutes_per_month: 100, max_concurrent_calls: 2, max_agents: agents, max_seats: 5, price_inr_month: price,
});
const now = Date.now();
const iso = (days: number) => new Date(now + days * 86_400_000).toISOString();
const BILLING: Billing = {
  plan: plan("growth", "Growth", 10, "4999"), status: "active", provider: "manual", self_serve: false, payments_enabled: true, paid_until: null, period_start: iso(-10), period_end: iso(20),
  minutes: { used: 90, limit: 150 }, concurrent_calls: { used: 0, limit: 2 }, agents: { used: 4, limit: 10 }, seats: { used: 2, limit: 5 },
  blocked: null, blocked_message: null, usage: [], daily_minutes: [], aggregated_at: null,
};
const DETAILS: BillingDetails = {
  plan_credits: 100, bought_credits: 50, used_credits: 90, previous_used: 40,
  by_type: [{ key: "campaign", name: null, credits: 88, calls: 30 }],
  by_agent: [{ key: "a1", name: "Asha", credits: 88, calls: 30 }],
  by_campaign: [], other: [{ key: "instant_page", name: null, credits: 2, calls: 0 }],
};
const PAYMENT: Payment = {
  id: "p1", kind: "credits", pack: "mini", status: "paid", credits: 50, amount_paise: 24900, currency: "INR", free: false, refunded: false, at: iso(-2), payment_id: "pay_X",
  bought_by: "Priya", starts_at: null, ends_at: null,
};

function open(path = "/billing", role: "owner" | "manager" = "owner", change: Partial<Billing> = {}, more: Partial<BillingDetails> = {}) {
  const switched: unknown[] = [];
  mockApi(
    {
      "GET /api/v1/billing": () => json({ ...BILLING, ...change }),
      "GET /api/v1/billing/details": () => json({ ...DETAILS, ...more }),
      "GET /api/v1/billing/plans": () => json([plan("trial", "Free", 1, "0"), BILLING.plan, plan("scale", "Scale", 20, "9999")]),
      "GET /api/v1/billing/credits/packs": () => json({ enabled: false, key_id: "", packs: [] }),
      "GET /api/v1/billing/addons": () => json([]),
      "GET /api/v1/billing/payments": () => json({ items: [PAYMENT], total: 1, page: 1, page_size: 25 }),
      "POST /api/v1/billing/plan": ({ body }) => {
        switched.push(body);
        return json(plan("trial", "Free", 1, "0"));
      },
      "POST /api/v1/billing/plan/order": ({ body }) => {
        switched.push({ order: body });
        return json({ error: { code: "payments_off", message: "Payments are off" } }, 409);
      },
    },
    { me: makeMe(role) },
  );
  renderApp(path);
  return switched;
}

describe("billing page", () => {
  it("shows credits left, when they run out and where they went", async () => {
    open();
    const meter = await screen.findByRole("meter", { name: "Credits left this month" }, LAZY);
    expect(meter).toHaveAttribute("aria-valuenow", "60");
    expect(screen.getByText("100 from your plan + 50 bought or added")).toBeInTheDocument();
    expect(screen.getByText("9.00 credits a day")).toBeInTheDocument(); // 90 in 10 days: 60 last under 7 more
    expect(screen.getByText(/run out around/)).toBeInTheDocument();
    const where = screen.getByRole("table", { name: "Where your credits went" });
    expect(within(where).getByRole("row", { name: /Campaign calls.*30.*88.*98%/ })).toBeInTheDocument();
    expect(within(where).getByText("Building lead pages")).toBeInTheDocument();
  });

  it("counts the pace from the first use, not from the start of the month", async () => {
    open("/billing", "owner", {}, { first_use_at: iso(-5) });
    expect(await screen.findByText("18.00 credits a day", {}, LAZY)).toBeInTheDocument(); // 90 in 5 days
    cleanup();
    open("/billing", "owner", {}, { first_use_at: iso(-1) });
    expect(await screen.findByText("Shown after the first few days of use.", {}, LAZY)).toBeInTheDocument();
  });

  it("asks before switching plan, and says what will be over the limit", async () => {
    const switched = open("/billing?tab=plans", "owner", { self_serve: true });
    fireEvent.click(await screen.findByRole("button", { name: "Switch to Free" }, LAZY));
    expect(screen.getByText(/You have 4 agents and this plan allows 1/)).toBeInTheDocument();
    expect(switched).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Confirm", hidden: true }));
    await waitFor(() => expect(switched).toEqual([{ code: "trial" }]));
  });

  it("sells a plan for a month, and never gives one away", async () => {
    open("/billing?tab=plans", "owner", { paid_until: iso(12) });
    fireEvent.click(await screen.findByRole("button", { name: "Buy Scale for a month" }, LAZY));
    expect(screen.getByText(/You pay ₹9,999 for one month/)).toBeInTheDocument();
    expect(screen.getByText(/those days are lost/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add a month", hidden: true })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Switch to|Buy Free/, hidden: true })).not.toBeInTheDocument();
  });

  it("lists payments for admins only", async () => {
    open("/billing?tab=payments");
    expect(await screen.findByText("pay_X", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText("₹249")).toBeInTheDocument();
  });

  it("hides payments from a manager", async () => {
    open("/billing?tab=payments", "manager");
    expect(await screen.findByRole("tab", { name: "Overview", selected: true }, LAZY)).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Payments" })).not.toBeInTheDocument();
  });
});
