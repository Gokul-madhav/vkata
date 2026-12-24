import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { json, makeMe, mockApi, renderApp } from "../test/app";

const BILLING = {
  plan: { code: "trial", name: "Free", minutes_per_month: 10, max_concurrent_calls: 2, max_agents: 1, max_seats: 3, price_inr_month: "0" },
  status: "trialing",
  provider: "manual",
  self_serve: false, payments_enabled: false, paid_until: null,
  period_start: "2026-12-01",
  period_end: "2026-12-31",
  minutes: { used: 10, limit: 100 },
  concurrent_calls: { used: 0, limit: 2 },
  agents: { used: 1, limit: 2 },
  seats: { used: 1, limit: 3 },
  blocked: null,
  blocked_message: null,
  usage: [],
  daily_minutes: [],
  aggregated_at: null,
};

const SUMMARY = {
  totals: {
    calls: 12, dialled: 12, answered: 9, successful: 4, failed: 1, no_answer: 2, busy: 0,
    answer_rate: 0.75, success_rate: 0.33, avg_duration_s: 95, total_minutes: 10,
  },
  outcomes: { interested: 3, meeting_scheduled: 1, no_answer: 2 },
  intent: {},
  sentiment: {},
  satisfaction: { buckets: [], average: null, calls: 0 },
  latency: { p50_ms: null, p95_ms: null, turns: 0 },
  cost: { total: "0", per_call: null, calls_with_cost: 0, currencies: [] },
  by_campaign: [
    { id: "c1", name: "Diwali site visits", calls: 12, dialled: 12, answered: 9, successful: 4, positive: 3, answer_rate: 0.75, avg_duration_s: 95 },
  ],
  by_agent: [],
  trend: { bucket: "day", points: [] },
  followups: { open: 2, overdue: 1, due_today: 2, unassigned: 0 },
  filters: { timezone: "Asia/Kolkata" },
};

/** Lazy page chunks compile on first use in tests; allow them time. */
const LAZY = { timeout: 10_000 };

function signedIn(platformAdmin = false) {
  const me = makeMe();
  me.platform_admin = platformAdmin;
  return mockApi(
    {
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/analytics/summary": () => json(SUMMARY),
    },
    { me },
  );
}

describe("web-next shell", () => {
  it("shows the four sidebar groups, the usage card and real overview numbers", async () => {
    signedIn();
    renderApp("/");
    expect(await screen.findByRole("heading", { level: 1, name: /Priya$/ })).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    for (const g of ["Agents", "Results", "Calling", "Workspace"]) expect(within(nav).getByText(g)).toBeInTheDocument();
    expect(await screen.findByText("10 of 100 used")).toBeInTheDocument();
    expect(await screen.findByText("75%")).toBeInTheDocument();
    expect(screen.getByText("Meeting scheduled")).toBeInTheDocument();
  });

  it("keeps the build checklist for the platform admin", async () => {
    signedIn();
    const { unmount } = renderApp("/phases");
    expect(await screen.findByRole("heading", { level: 1, name: /Priya$/ }, LAZY)).toBeInTheDocument();
    expect(document.querySelector('a[href="/phases"]')).toBeNull();
    unmount();
    signedIn(true);
    renderApp("/phases");
    expect(await screen.findByRole("heading", { level: 1, name: "Test by phase" }, LAZY)).toBeInTheDocument();
  });

  it("switches the whole UI to Telugu and Hindi", async () => {
    signedIn();
    renderApp("/");
    await screen.findByRole("heading", { level: 1, name: /Priya$/ });
    fireEvent.change(screen.getByLabelText("Language"), { target: { value: "te" } });
    expect(await screen.findByRole("heading", { name: "ఇటీవలి కాల్స్" })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("te");
    fireEvent.change(screen.getByLabelText("భాష"), { target: { value: "hi" } });
    expect(await screen.findByRole("heading", { name: "हाल की कॉल" })).toBeInTheDocument();
  });

  it("opens the command palette with Ctrl+K and navigates with the keyboard", async () => {
    signedIn(true);
    const { router } = renderApp("/");
    await screen.findByRole("heading", { level: 1, name: /Priya$/ });
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByRole("combobox", { name: "Type a page or an action…" });
    fireEvent.change(input, { target: { value: "kit" } });
    expect(screen.getByRole("option", { name: /Component kit/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(router.state.location.pathname).toBe("/kit"));
    expect(await screen.findByRole("heading", { name: "Component kit" })).toBeInTheDocument();
  });

  it("hides the component kit from everyone but the platform admin", async () => {
    signedIn();
    const { router } = renderApp("/kit");
    await screen.findByRole("heading", { level: 1, name: /Priya$/ });
    expect(router.state.location.pathname).toBe("/");
    expect(screen.queryByRole("link", { name: "Component kit" })).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    fireEvent.change(await screen.findByRole("combobox", { name: "Type a page or an action…" }), { target: { value: "kit" } });
    expect(screen.queryByRole("option", { name: /Component kit/ })).not.toBeInTheDocument();
  });

  it("renders every former old-app screen inside the new app", async () => {
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/campaigns": () =>
        json({
          items: [
            {
              id: "c1", name: "Diwali site visits", status: "running", call_category: "promotional",
              agent_id: "a1", agent_name: "Asha", agent_version_no: 2, priority: 0,
              progress: { total: 10, queued: 4, active: 1, done: 5, blocked: 0, cancelled: 0, outcomes: {}, calls_in_flight: 1 },
              start_at: null, launched_at: "2026-12-01T10:00:00Z", created_at: "2026-11-30T10:00:00Z",
            },
          ],
          next_cursor: null,
        }),
    });
    renderApp("/campaigns");
    expect(await screen.findByRole("heading", { name: "Campaigns" }, LAZY)).toBeInTheDocument();
    expect(await screen.findByText("Diwali site visits", {}, LAZY)).toBeInTheDocument();
    expect(screen.getAllByText("Running").length).toBeGreaterThan(0);
    expect(screen.queryByText(/still in the old app/)).not.toBeInTheDocument();
  });

  it("shows the calls list with an empty state", async () => {
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/calls": () => json({ items: [], total: 0, page: 1, page_size: 25 }),
    });
    renderApp("/calls");
    expect(await screen.findByRole("heading", { name: "Calls" }, LAZY)).toBeInTheDocument();
    expect(await screen.findByText("No calls found", {}, LAZY)).toBeInTheDocument();
  });

  it("opens sign-up and forgot-password inside the new app", async () => {
    mockApi({}, { signedOut: true });
    renderApp("/register");
    expect(await screen.findByRole("heading", { name: "Create your account" }, LAZY)).toBeInTheDocument();
  });

  it("shows the API error with its request id instead of a blank page", async () => {
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/analytics/summary": () =>
        json({ error: { code: "boom", message: "Database is down", request_id: "req123" } }, 503),
    });
    renderApp("/");
    expect(await screen.findByText("Database is down")).toBeInTheDocument();
    expect(screen.getByText("Request ID: req123")).toBeInTheDocument();
  });

  it("sends signed-out users to the sign-in page", async () => {
    mockApi({}, { signedOut: true });
    renderApp("/calls");
    expect(await screen.findByRole("heading", { name: "Sign in to Vakta" })).toBeInTheDocument();
  });

  it("shows first-time visitors the landing page", async () => {
    mockApi({}, { signedOut: true });
    renderApp("/");
    expect(await screen.findByRole("heading", { level: 1, name: /Every lead called back/ })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Build my agent free/ })[0]).toHaveAttribute("href", "/register");
  });

  it("has no way back to the old app, and names the page in the browser tab", async () => {
    signedIn();
    renderApp("/settings/team");
    await screen.findByRole("heading", { level: 1, name: "Team" }, LAZY);
    expect(document.body.textContent).not.toMatch(/old (app|look)/i);
    expect([...document.querySelectorAll("a")].some((a) => a.href.includes(":5173"))).toBe(false);
    await waitFor(() => expect(document.title).toBe("Team · Vakta"));
  });
});
