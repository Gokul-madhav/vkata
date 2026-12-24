import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Role } from "../api/auth";
import { json, makeMe, mockApi, renderApp } from "../test/app";

const LAZY = { timeout: 10_000 };

function open(path: string, role: Role) {
  const plan = { code: "growth", name: "Growth", minutes_per_month: 100, max_concurrent_calls: 2, max_agents: 3, max_seats: 5, price_inr_month: "4999" };
  mockApi(
    {
      "GET /api/v1/billing": () =>
        json({
          plan, status: "active", provider: "manual", self_serve: false, payments_enabled: true, paid_until: null,
          period_start: "2026-12-01T00:00:00Z", period_end: "2027-01-01T00:00:00Z",
          minutes: { used: 10, limit: 100 }, concurrent_calls: { used: 0, limit: 2 }, agents: { used: 1, limit: 3 }, seats: { used: 1, limit: 5 },
          blocked: null, blocked_message: null, usage: [], daily_minutes: [], aggregated_at: null,
        }),
      "GET /api/v1/billing/details": () =>
        json({ plan_credits: 100, bought_credits: 0, used_credits: 10, previous_used: 0, by_type: [], by_agent: [], by_campaign: [], other: [] }),
      "GET /api/v1/billing/plans": () => json([plan]),
      "GET /api/v1/billing/credits/packs": () => json({ enabled: true, key_id: "k", packs: [{ code: "mini", credits: 50, rupees: 249 }] }),
      "GET /api/v1/billing/addons": () => json([]),
      "GET /api/v1/campaigns": () => json({ items: [], next_cursor: null }),
      "GET /api/v1/contacts/tags": () => json([]),
      "GET /api/v1/contacts": () =>
        json({ items: [{ id: "c1", name: "Ravi", phone_e164: "+919876543210", tags: [], consent_purposes: [], suppressed: false, status: "active" }], next_cursor: null }),
    },
    { me: makeMe(role) },
  );
  return renderApp(path);
}

describe("roles in the web app", () => {
  it.each(["/campaigns/new", "/contacts/import", "/agents/new"])("explains %s to a viewer instead of opening it", async (path) => {
    open(path, "viewer");
    expect(await screen.findByText("Your role can't do this", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText(/signed in as Viewer.*for a Manager or higher/)).toBeInTheDocument();
  });

  it("opens the campaign form for a manager", async () => {
    open("/campaigns/new", "manager");
    expect(await screen.findByRole("heading", { level: 1, name: "New campaign" }, LAZY)).toBeInTheDocument();
    expect(screen.queryByText("Your role can't do this")).not.toBeInTheDocument();
  });

  it.each([
    ["viewer", 0],
    ["agent", 0],
    ["manager", 1],
  ] as const)("lets a %s see full numbers, and export: %i button", async (role, buttons) => {
    open("/contacts", role);
    expect((await screen.findAllByText("+919876543210", {}, LAZY)).length).toBeGreaterThan(0);
    expect(screen.queryAllByRole("button", { name: "Export CSV" })).toHaveLength(buttons);
  });

  it("offers buying credits to admins only", async () => {
    const { unmount } = open("/billing?tab=plans", "manager");
    expect((await screen.findAllByText("Only admins and owners can buy credits.", {}, LAZY)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /^Buy/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Add credits" })).not.toBeInTheDocument();
    unmount();
    open("/billing?tab=plans", "admin");
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Buy/ }).length).toBeGreaterThan(0), LAZY);
    expect(screen.getByRole("link", { name: "Add credits" })).toBeInTheDocument();
  });
});
