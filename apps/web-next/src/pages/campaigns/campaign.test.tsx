import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PERSON_RESULTS } from "../../api/campaigns";
import { json, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 10_000 };
const DRAFT = {
  id: "c1", name: "Diwali", status: "draft", call_category: "service", agent_id: "a1", agent_name: "Asha", agent_version_no: 1,
  agent_version_id: "v1", phone_number_id: "n1", phone_number: "+914012345678", audience: { tags: [], source: null }, concurrency: 1,
  max_attempts: 1, retry_delay_minutes: 60, window_start: "10:00", window_end: "19:00", weekdays: [0, 1, 2, 3, 4, 5, 6], content_category: null,
  scheduled_at: null, started_at: null, stopped_at: null, completed_at: null, created_at: "2026-12-24T06:00:00Z", updated_at: "2026-12-24T06:00:00Z",
  progress: { total: 0, queued: 0, active: 0, done: 0, blocked: 0, cancelled: 0, outcomes: {} },
};
const FACTS = {
  ready: true, campaign_reasons: [], audience_total: 3, audience_checked: 3, callable_now: 3, blocked: {}, temporary: [],
  window: { start: "09:00", end: "21:00" }, will_call: 3, called_last_day: 2, credits_left: 4, credits_max: 15, credits_usual: null,
};

function open(campaign: object, more: Parameters<typeof mockApi>[0] = {}) {
  const mock = mockApi({
    "GET /api/v1/campaigns/c1": () => json(campaign),
    "GET /api/v1/campaigns/c1/preflight": () => json(FACTS),
    ...more,
  });
  renderApp("/campaigns/c1");
  return mock;
}
const posts = (mock: ReturnType<typeof mockApi>, end: string) => mock.mock.calls.filter(([url, init]) => init?.method === "POST" && String(url).endsWith(end));

describe("starting and stopping a campaign", () => {
  it("says people wait for calling hours, not that they will be skipped", async () => {
    const facts = { ...FACTS, callable_now: 0, blocked: { outside_calling_window: 2, no_consent: 1 }, temporary: ["not_a_calling_day", "outside_calling_window"] };
    open(DRAFT, {
      "GET /api/v1/campaigns/c1/preflight": () => json(facts),
      "GET /api/v1/compliance/reference": () => json({ reasons: { outside_calling_window: "Outside the allowed calling hours.", no_consent: "No consent." } }),
    });
    expect(await screen.findByText(/Outside calling hours right now\. Calls wait until/, {}, LAZY)).toBeInTheDocument();
    expect(await screen.findByText("No consent.")).toBeInTheDocument();
    expect(screen.queryByText("Outside the allowed calling hours.")).not.toBeInTheDocument();
  });

  it("says why people wait, and from when", async () => {
    open({
      ...DRAFT, status: "running", progress: { ...DRAFT.progress, total: 6, queued: 6 },
      waiting: [{ why: "hours", people: 5, at: "2026-12-25T04:30:00Z" }, { why: "lines", people: 1, at: null }],
    });
    expect(await screen.findByText(/5 people: it is outside calling hours\. From .*\d/, {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText("1 person: all lines are busy; they are called as lines free up.")).toBeInTheDocument();
  });

  it("names a person whose data was erased", async () => {
    const person = { contact_id: "p1", name: "", to_masked: "", result: "silent", call_id: "k1", summary: "Nobody spoke." };
    const counts = { ...Object.fromEntries(PERSON_RESULTS.map((r) => [r, 0])), silent: 1 };
    const done = { ...DRAFT, status: "completed", progress: { ...DRAFT.progress, total: 1, done: 1 } };
    open(done, { "GET /api/v1/campaigns/c1/results": () => json({ reached: 0, counts, items: [person], total: 1, page: 1, page_size: 25 }) });
    expect(await screen.findByText("Deleted contact")).toBeInTheDocument();
  });

  it("shows what came of every person, and doesn't call a campaign a success when nobody spoke", async () => {
    const none = Object.fromEntries(PERSON_RESULTS.map((r) => [r, 0]));
    const person = { contact_id: "p1", name: "Sudha", to_masked: "+91******3210", result: "interested", call_id: "k1", summary: "Wants a check-up." };
    const page = (counts: object, reached: number, items: object[]) => json({ reached, counts: { ...none, ...counts }, items, total: items.length, page: 1, page_size: 25 });
    const done = { ...DRAFT, status: "completed", progress: { ...DRAFT.progress, total: 3, done: 3, outcomes: { completed: 2, no_answer: 1 } } };
    const mock = open(done, { "GET /api/v1/campaigns/c1/results": () => page({ interested: 1, silent: 1, not_reached: 1 }, 1, [person]) });
    expect(await screen.findByText("of 3 people talked to the agent (33%)", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Call with Sudha" })).toHaveAttribute("href", "/calls/k1");
    fireEvent.click(screen.getByRole("button", { name: /^Interested/ }));
    await waitFor(() => expect(mock.mock.calls.some(([url]) => String(url).includes("result=interested"))).toBe(true));
    expect(screen.getByRole("link", { name: "Open these calls" })).toHaveAttribute("href", "/calls?campaign_id=c1&outcome=interested");
    cleanup();

    open(done, { "GET /api/v1/campaigns/c1/results": () => page({ silent: 1, not_reached: 2 }, 0, []) });
    expect(await screen.findByText("Finished, but nobody talked to the agent", {}, LAZY)).toBeInTheDocument();
  });

  it("shows one moment: still to call and finished agree, and a failed call says why", async () => {
    const none = Object.fromEntries(PERSON_RESULTS.map((r) => [r, 0]));
    const person = { contact_id: "p1", name: "Sudha", to_masked: "+91******3210", result: "not_reached", call_id: "k1", summary: "The call could not be connected.", status: "failed", reason: "", hangup_cause: "Invalid Destination" };
    // The list was read a moment earlier, when one person still waited.
    const old = { reached: 0, counts: { ...none, waiting: 1, not_reached: 3 }, items: [person], total: 4, page: 1, page_size: 25 };
    open(
      { ...DRAFT, status: "completed", progress: { ...DRAFT.progress, total: 4, done: 4 }, results: { reached: 0, counts: { ...none, not_reached: 4 } } },
      { "GET /api/v1/campaigns/c1/results": () => json(old) },
    );
    expect(await screen.findByText("This phone number does not work.", {}, LAZY)).toBeInTheDocument();
    expect(screen.queryByText("The call could not be connected.")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Still to call/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Not reached/ })).toHaveTextContent("4");
  });

  it("asks once, with the people, the credits and who was rung today", async () => {
    const mock = open(DRAFT, { "POST /api/v1/campaigns/c1/start": () => json({ campaign: { ...DRAFT, status: "running" }, jobs_created: 3 }, 202) });
    fireEvent.click(await screen.findByRole("button", { name: "Start now" }, LAZY));
    const box = await screen.findByRole("dialog");
    expect(await within(box).findByText(/15/)).toBeInTheDocument();
    expect(box).toHaveTextContent("3 people");
    expect(box).toHaveTextContent(/2 .*24 hours/);
    expect(posts(mock, "/start")).toHaveLength(0);
    fireEvent.click(within(box).getByRole("button", { name: "Start now" }));
    await waitFor(() => expect(posts(mock, "/start")).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("refuses a start time that is over, without asking the server", async () => {
    const mock = open(DRAFT);
    fireEvent.change(await screen.findByLabelText("Start at", {}, LAZY), { target: { value: "2020-01-01T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Schedule" }));
    expect(await screen.findByText(/already over/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(posts(mock, "/schedule")).toHaveLength(0);
  });

  it("closes the box after Stop worked, and shows the reason in it when it did not", async () => {
    let works = false;
    open({ ...DRAFT, status: "scheduled" }, {
      "POST /api/v1/campaigns/c1/stop": () => (works ? json({ ...DRAFT, status: "stopped" }) : json({ error: { code: "x", message: "Try again soon." } }, 409)),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }, LAZY));
    const box = await screen.findByRole("dialog");
    fireEvent.click(within(box).getByRole("button", { name: "Stop for good" }));
    expect(await within(box).findByText("Try again soon.")).toBeInTheDocument();
    works = true;
    fireEvent.click(within(box).getByRole("button", { name: "Stop for good" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});
