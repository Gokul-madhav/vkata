import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Billing, Plan } from "../api/billing";
import type { Delivery, Endpoint, IntegrationState } from "../api/integrations";
import { json, makeMe, mockApi, renderApp } from "../test/app";

const trial: Plan = { code: "trial", name: "Trial", minutes_per_month: 100, max_concurrent_calls: 2, max_agents: 2, max_seats: 3, price_inr_month: "0.00" };
const plans: Plan[] = [
  trial,
  { code: "starter", name: "Starter", minutes_per_month: 1000, max_concurrent_calls: 5, max_agents: 5, max_seats: 5, price_inr_month: "4999.00" },
];

const billing: Billing = {
  plan: trial,
  status: "trialing",
  provider: "manual",
  self_serve: true,
  period_start: "2026-12-01T00:00:00Z",
  period_end: "2027-01-01T00:00:00Z",
  minutes: { used: 100, limit: 100 },
  concurrent_calls: { used: 0, limit: 2 },
  agents: { used: 1, limit: 2 },
  seats: { used: 1, limit: 3 },
  blocked: "minutes_exhausted",
  blocked_message: "This month's call minutes are used up.",
  usage: [
    { metric: "call_minutes", unit: "minutes", quantity: "100.000", calls: 12 },
    { metric: "stt_audio_seconds", unit: "seconds", quantity: "4210.500", calls: 9 },
  ],
  daily_minutes: [
    { day: "2026-12-01", minutes: 40 },
    { day: "2026-12-02", minutes: 60 },
  ],
  aggregated_at: "2026-12-02T10:00:00Z",
};

const sheets: IntegrationState = {
  kind: "google_sheets",
  title: "Google Sheets",
  description: "Adds a row to a Google Sheet for every analysed call.",
  status: "disconnected",
  account_email: null,
  spreadsheet_url: null,
  include_phone: false,
  events: ["call.analyzed"],
  last_error: null,
  last_delivery_at: null,
  connected_at: null,
};

const endpoint: Endpoint = {
  id: "e1",
  url: "https://hooks.example.com/vkata",
  description: "CRM",
  events: ["call.completed"],
  active: true,
  secret_hint: "…abcd",
  created_at: "2026-12-02T09:00:00Z",
  last_delivery_status: "failed",
  last_delivery_at: "2026-12-02T09:05:00Z",
};

const failed: Delivery = {
  id: "d1",
  event_id: "ev1",
  event_type: "call.completed",
  target: endpoint.url,
  endpoint_id: "e1",
  integration_id: null,
  status: "failed",
  attempts: 6,
  next_attempt_at: null,
  last_status_code: 500,
  last_error: "The endpoint answered HTTP 500.",
  response_ms: 120,
  delivered_at: null,
  replay_of: null,
  created_at: "2026-12-02T09:00:00Z",
  call_id: "c1",
  followup_id: null,
};

describe("Phase 9 billing", () => {
  it("shows limits, the block and lets the owner switch plan", async () => {
    let switched = "";
    mockApi({
      "GET /api/v1/billing": () => json(billing),
      "GET /api/v1/billing/plans": () => json(plans),
      "POST /api/v1/billing/plan": ({ body }) => {
        switched = (body as { code: string }).code;
        return json(plans[1]);
      },
    });
    renderApp("/billing");
    expect(await screen.findByText("Trial plan")).toBeInTheDocument();
    expect(screen.getByText("Calls are paused by your plan")).toBeInTheDocument();
    expect(screen.getByText("Limit reached")).toBeInTheDocument();
    expect(screen.getByText("Speech-to-text")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Switch to Starter" }));
    await waitFor(() => expect(switched).toBe("starter"));
  });

  it("does not offer plan changes below owner", async () => {
    mockApi(
      { "GET /api/v1/billing": () => json({ ...billing, blocked: null, blocked_message: null }), "GET /api/v1/billing/plans": () => json(plans) },
      { me: makeMe("admin") },
    );
    renderApp("/billing");
    expect(await screen.findByText("Trial plan")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Switch to/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Only the owner can change the plan/)).toBeInTheDocument();
  });
});

describe("Phase 9 integrations", () => {
  it("adds an endpoint, shows the secret once, and replays a delivery", async () => {
    let created: unknown = null;
    let replayed = false;
    mockApi({
      "GET /api/v1/integrations": () => json([sheets]),
      "GET /api/v1/webhooks/endpoints": () => json(created ? [endpoint] : []),
      "POST /api/v1/webhooks/endpoints": ({ body }) => {
        created = body;
        return json({ ...endpoint, secret: "whsec_supersecretvalue" }, 201);
      },
      "GET /api/v1/webhooks/deliveries": () => json({ items: [failed], total: 1, page: 1, page_size: 25 }),
      "POST /api/v1/webhooks/deliveries/d1/replay": () => {
        replayed = true;
        return json({ ...failed, id: "d2", status: "pending", replay_of: "d1" }, 202);
      },
    });
    renderApp("/integrations");
    expect(await screen.findByRole("button", { name: "Connect Google Sheets" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Google client ID"), { target: { value: "1-a.apps.googleusercontent.com" } });
    fireEvent.change(screen.getByLabelText("Google client secret"), { target: { value: "shh" } });
    expect(screen.getByRole("button", { name: "Connect Google Sheets" })).toBeEnabled();
    fireEvent.change(screen.getByLabelText("URL"), { target: { value: "https://hooks.example.com/vkata" } });
    fireEvent.click(screen.getByRole("button", { name: "Add endpoint" }));
    expect(await screen.findByText("whsec_supersecretvalue")).toBeInTheDocument();
    expect(created).toEqual({ url: "https://hooks.example.com/vkata", description: "", events: ["call.completed", "call.analyzed"] });
    fireEvent.click(screen.getByRole("button", { name: "I've stored it" }));
    expect(screen.queryByText("whsec_supersecretvalue")).not.toBeInTheDocument();
    expect(await screen.findByText("The endpoint answered HTTP 500.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Replay" }));
    await waitFor(() => expect(replayed).toBe(true));
  });

  it("is admin only", async () => {
    mockApi({}, { me: makeMe("manager") });
    renderApp("/integrations");
    expect(await screen.findByText(/Only admins and owners/)).toBeInTheDocument();
  });
});
