import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { AnalyticsSummary } from "../api/analytics";
import type { FollowUpItem } from "../api/followups";
import { json, makeMe, mockApi, renderApp } from "../test/app";

const summary: AnalyticsSummary = {
  totals: {
    calls: 6,
    dialled: 6,
    answered: 3,
    successful: 3,
    failed: 1,
    no_answer: 1,
    busy: 1,
    answer_rate: 0.5,
    success_rate: 0.5,
    avg_duration_s: 60,
    total_minutes: 3.5,
  },
  outcomes: { interested: 1, busy: 1 },
  intent: { high: 2, low: 1 },
  sentiment: { positive: 1 },
  satisfaction: { buckets: [{ from: 80, to: 100, calls: 1 }], average: 56.7, calls: 3 },
  latency: { p50_ms: 1100, p95_ms: 1370, turns: 4 },
  cost: { total: "1.50000", per_call: "0.50000", calls_with_cost: 3, currencies: ["INR"] },
  by_campaign: [{ id: "camp-1", name: "Diwali offer", calls: 3, dialled: 3, answered: 2, successful: 2, positive: 1, answer_rate: 0.6667, avg_duration_s: 45 }],
  by_agent: [],
  trend: {
    bucket: "day",
    points: [
      { period: "2026-12-01", calls: 3, answered: 2, successful: 2 },
      { period: "2026-12-02", calls: 3, answered: 1, successful: 1 },
    ],
  },
  followups: { open: 2, overdue: 1, due_today: 0, unassigned: 2 },
  filters: { timezone: "Asia/Kolkata" },
};

const task: FollowUpItem = {
  id: "f1",
  kind: "callback",
  status: "open",
  priority: "normal",
  details: "Wants a call tomorrow evening.",
  requested_time: "tomorrow evening",
  notes: "",
  source: "analysis:R1",
  due_at: "2026-12-01T10:00:00Z",
  assigned_to: null,
  assignee_name: null,
  call_id: "call-1",
  contact_id: "c1",
  contact_name: "Ravi",
  to_masked: "+91******2573",
  campaign_id: "camp-1",
  campaign_name: "Diwali offer",
  callback_at: null,
  callback_call_id: null,
  callback_status: null,
  created_at: "2026-12-01T09:00:00Z",
};

const common = {
  "GET /api/v1/campaigns": () => json({ items: [], next_cursor: null }),
  "GET /api/v1/agents": () => json({ items: [], next_cursor: null }),
};

describe("Phase 8 dashboard", () => {
  it("shows the overview from real analytics", async () => {
    mockApi({ ...common, "GET /api/v1/analytics/summary": () => json(summary) });
    renderApp("/");
    expect(await screen.findByText("Last 30 days")).toBeInTheDocument();
    expect(screen.getByText("3 answered")).toBeInTheDocument(); // answer-rate tile hint
    expect(screen.getByText("Follow-ups open")).toBeInTheDocument();
    expect(screen.getByText("1.10 s")).toBeInTheDocument(); // latency p50
  });

  it("filters analytics through the URL and shows a table view of the trend", async () => {
    const seen: string[] = [];
    const api = mockApi({
      ...common,
      "GET /api/v1/analytics/summary": () => json(summary),
    });
    renderApp("/analytics");
    expect(await screen.findByRole("heading", { name: "Calls over time" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Diwali offer" })).toHaveAttribute("href", "/calls?campaign_id=camp-1");
    fireEvent.change(screen.getByLabelText("Intent"), { target: { value: "high" } });
    await waitFor(() => {
      for (const [url] of api.mock.calls) seen.push(String(url));
      expect(seen.some((u) => u.includes("analytics/summary") && u.includes("intent=high"))).toBe(true);
    });
    fireEvent.click(screen.getByRole("button", { name: "Show table" }));
    expect(screen.getByRole("columnheader", { name: "Answered" })).toBeInTheDocument();
  });

  it("assigns a follow-up and schedules a callback", async () => {
    const patched: unknown[] = [];
    let callback: unknown = null;
    mockApi({
      "GET /api/v1/followups": () => json({ items: [task], total: 1, page: 1, page_size: 50 }),
      "GET /api/v1/followups/assignees": () => json([{ user_id: "u2", name: "Asha", role: "agent" }]),
      "PATCH /api/v1/followups/f1": ({ body }) => {
        patched.push(body);
        return json({ ...task, assigned_to: "u2", assignee_name: "Asha" });
      },
      "POST /api/v1/followups/f1/callback": ({ body }) => {
        callback = body;
        return json({ ...task, callback_at: "2026-12-03T12:30:00Z", callback_status: "queued" });
      },
    });
    renderApp("/followups");
    expect(await screen.findByText("Call back")).toBeInTheDocument();
    expect(screen.getAllByText("Overdue")).toHaveLength(2); // the filter chip and the badge
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByRole("option", { name: "Asha" });
    fireEvent.change(screen.getByLabelText("Assigned to"), { target: { value: "u2" } });
    await waitFor(() => expect(patched).toEqual([{ assigned_to: "u2" }]));
    fireEvent.change(screen.getByLabelText("Schedule a callback"), { target: { value: "2026-12-03T18:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Schedule callback" }));
    await waitFor(() => expect(callback).toEqual({ at: new Date("2026-12-03T18:00").toISOString() }));
  });

  it("hides editing from viewers", async () => {
    mockApi(
      { "GET /api/v1/followups": () => json({ items: [task], total: 1, page: 1, page_size: 50 }) },
      { me: makeMe("viewer") },
    );
    renderApp("/followups");
    fireEvent.click(await screen.findByRole("button", { name: "Open" }));
    expect(screen.queryByLabelText("Assigned to")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Schedule callback" })).not.toBeInTheDocument();
  });
});
