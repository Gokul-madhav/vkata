import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { json, makeMe, mockApi, renderApp } from "../../test/app";

const page = (items: unknown[]) => () => json({ items, total: items.length, page: 1, page_size: 25 });

const summary = (calls: number) => () =>
  json({
    totals: { calls, dialled: calls, answered: 9, successful: 4, failed: 1, no_answer: 2, busy: 0, answer_rate: 0.75, success_rate: 0.3, avg_duration_s: 95, total_minutes: 10 },
    outcomes: calls ? { interested: 3 } : {},
    trend: { bucket: "day", points: [] },
    followups: { open: 2, overdue: 1, due_today: 2, unassigned: 0 },
  });

const AGENT = { id: "a1", name: "Asha", description: "", languages: ["te-IN"], status: "published", has_unpublished_changes: false, current_version_no: 1, created_at: "", updated_at: "" };
const call = (id: string, name: string, extra: object) => ({
  id, contact_name: name, to_masked: "+91******10", agent_name: "Asha", status: "completed", analysis_outcome: null, queued_at: "2026-12-19T05:00:00Z", called_at: "2026-12-19T05:00:00Z", duration_s: 60, ...extra,
});
const campaign = (id: string, status: string) => ({
  id, name: `Campaign ${id}`, status, progress: { total: 10, queued: 4, active: 1, done: 4, blocked: 1, cancelled: 0, outcomes: {}, calls_in_flight: 1 },
});

const WORKING = {
  "GET /api/v1/agents": page([AGENT]),
  "GET /api/v1/analytics/summary": summary(12),
  "GET /api/v1/calls": page([call("k1", "Ravi", { analysis_outcome: "interested" }), call("k2", "Meena", { status: "no_answer", direction: "inbound" })]),
  "GET /api/v1/followups": page([{ id: "f1", kind: "callback", status: "open", details: "Wants a site visit", contact_name: "Suresh", call_id: "k1", due_at: null }]),
  "GET /api/v1/campaigns": page([campaign("old", "completed"), campaign("live", "running")]),
  "GET /api/v1/contacts": page([]),
  "GET /api/v1/phone-numbers": () => json([]),
};

describe("Home", () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn(); // not in jsdom
  });

  it("shows a working org its calls, follow-ups, campaigns and agents, each linked", async () => {
    mockApi(WORKING);
    renderApp("/");
    expect(await screen.findByRole("link", { name: /Ravi.*Interested/ }, { timeout: 10_000 })).toHaveAttribute("href", "/calls/k1");
    expect(screen.getByRole("link", { name: /Incoming call.*Meena.*No answer/ })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /Suresh.*Wants a site visit/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "1 overdue" })).toHaveAttribute("href", "/followups?show=overdue");
    // Running campaigns come before finished ones.
    expect((await screen.findAllByText(/^Campaign (live|old)$/)).map((e) => e.textContent)).toEqual(["Campaign live", "Campaign old"]);
    expect(screen.getAllByText("5 of 10 contacts finished")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "Test Asha" })).toHaveAttribute("href", "/agents/a1/test");
    // The next setup step is one click away, and the floating guide does not repeat it.
    expect(await screen.findByRole("heading", { name: "Next: Add your calling number" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Do it" })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
  });

  it("keeps the rest of Home when one list fails", async () => {
    mockApi({ ...WORKING, "GET /api/v1/followups": () => json({ error: { code: "internal", message: "Down" } }, 500) });
    renderApp("/");
    expect(await screen.findByText("Down", {}, { timeout: 10_000 })).toBeInTheDocument();
    expect(screen.getByText("Ravi")).toBeInTheDocument();
  });

  it("shows a new org only the steps, the builder and templates that fill it", async () => {
    mockApi({ ...WORKING, "GET /api/v1/agents": page([]), "GET /api/v1/calls": page([]), "GET /api/v1/campaigns": page([]), "GET /api/v1/analytics/summary": summary(0) });
    renderApp("/");
    const welcome = await screen.findByRole("dialog");
    fireEvent.click(within(welcome).getByRole("button", { name: /Build now/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Clinics/ }));
    expect(screen.getByLabelText<HTMLTextAreaElement>("Describe the agent").value).toMatch(/follow-up visit/);
    expect(screen.getByRole("button", { name: "Continue" })).toBeEnabled();
    // The person's own words are not replaced without asking; one template by another is fine.
    const box = screen.getByLabelText<HTMLTextAreaElement>("Describe the agent");
    fireEvent.change(box, { target: { value: "My own words" } });
    fireEvent.click(screen.getByRole("button", { name: /Clinics/ }));
    expect(box.value).toBe("My own words");
    fireEvent.click(screen.getByRole("button", { name: "Use the template" }));
    expect(box.value).toMatch(/follow-up visit/);
    expect(screen.queryByRole("heading", { name: "Recent calls" })).not.toBeInTheDocument();
    expect(screen.queryByText("No calls yet")).not.toBeInTheDocument();
  });

  it("hides building and setup from a viewer", async () => {
    mockApi(WORKING, { me: makeMe("viewer") });
    renderApp("/");
    expect(await screen.findByText("Ravi")).toBeInTheDocument();
    expect(screen.queryByLabelText("Describe the agent")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Test Asha" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "New campaign" })).not.toBeInTheDocument();
  });
});
