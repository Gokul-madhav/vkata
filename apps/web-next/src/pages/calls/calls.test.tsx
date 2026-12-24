import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { CallListItem } from "../../api/calls";
import { json, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 10_000 };
const row = (id: string, over: Partial<CallListItem>): CallListItem => ({
  id, campaign_id: null, contact_id: null, attempt_no: 1, provider: "fake", direction: "outbound", to_masked: "+91******1111", status: "completed",
  outcome: null, queued_at: new Date().toISOString(), called_at: new Date().toISOString(), answered_at: null, ended_at: null, duration_s: 65, billed_duration_s: 65, contact_name: null,
  campaign_name: null, agent_id: "a1", agent_name: "Asha", analysis_outcome: null, buying_intent: null, sentiment: null, cost_inr: null, summary: null, reason: "", ...over,
});
const VIEWS = { all: 3, live: 0, interested: 1, unanswered: 1, incoming: 0, problems: 1, answered: 1, talk_s: 65 };
const AGENT = { id: "a1", name: "Asha", current_version_no: 2 };
const DETAIL = {
  ...row("c9", { status: "ringing", duration_s: null }), agent_version_id: "v", from_e164: null, to_e164: null, provider_call_id: null, provider_request_id: null,
  hangup_cause: null, hangup_source: null, cost_amount: null, cost_currency: null, error: null, blocked_reasons: [], events: [], webhooks: [], recordings: [],
  end_reason: null, transcript: [], turn_metrics: [], usage: [], followups: [], contact: null, campaign: null, agent: null, cost: null,
};

function open(path: string) {
  const sent: unknown[] = [];
  const fetched = mockApi({
    "GET /api/v1/calls/views": () => json(VIEWS),
    "GET /api/v1/calls": () =>
      json({
        items: [
          row("c1", { contact_name: "Ravi", analysis_outcome: "interested", summary: "Ravi wants to visit the site on Sunday." }),
          row("c2", { status: "no_answer", duration_s: null }),
          row("c3", { status: "failed", duration_s: null, reason: "The phone company refused the call." }),
        ],
        total: 3, page: 1, page_size: 25,
      }),
    "GET /api/v1/agents": () => json({ items: [AGENT], next_cursor: null }),
    "GET /api/v1/agents/a1": () => json({ ...AGENT, has_unpublished_changes: true, config: { greeting: "Hello" } }),
    "GET /api/v1/agents/a1/versions": () => json({ items: [], next_cursor: null }),
    "GET /api/v1/phone-numbers": () => json([]),
    "GET /api/v1/test-numbers": () => json([{ id: "n1", e164: "+919876543210", label: "Me", consent_note: "", created_at: "" }]),
    "POST /api/v1/calls/test": ({ body }) => {
      sent.push(body);
      return json(row("c9", { status: "initiating" }), 202);
    },
    "GET /api/v1/calls/c9": () => json(DETAIL),
  });
  renderApp(path);
  return { sent, fetched };
}

describe("calls", () => {
  it("says what happened on each call and filters by view", async () => {
    const { fetched } = open("/calls");
    expect(await screen.findByText("Ravi wants to visit the site on Sunday.", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText("Nobody picked up.")).toBeInTheDocument();
    expect(screen.getByText("The phone company refused the call.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Today" })).toBeInTheDocument();
    const problems = await screen.findByRole("button", { name: "Problems 1" });
    fireEvent.click(problems);
    expect(problems).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(fetched.mock.calls.some(([u]) => String(u).includes("/calls?") && String(u).includes("view=problems"))).toBe(true));
  });

  it("calls any number from the test console once the person agreed", async () => {
    const { sent } = open("/agents/a1/test");
    fireEvent.click(await screen.findByRole("radio", { name: "Phone call" }, LAZY));
    expect(screen.getByText(/not published yet/)).toBeInTheDocument();
    const to = await screen.findByRole("combobox", { name: "Number to call" });
    const button = screen.getByRole("button", { name: "Call now" });
    fireEvent.change(to, { target: { value: "90000 11111" } });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to get a call/ }));
    // Another person: the tick does not carry over.
    fireEvent.change(to, { target: { value: "90000 22222" } });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /agreed to get a call/ }));
    fireEvent.click(button);
    expect(await screen.findByText("Ringing. Pick up the phone.")).toBeInTheDocument();
    expect(sent).toEqual([{ agent_id: "a1", to: "90000 22222", phone_number_id: null, consent_confirmed: true }]);
  });

  it("needs no tick for a saved number", async () => {
    open("/calls");
    fireEvent.click(await screen.findByRole("button", { name: "Make a call" }, LAZY));
    const box = within(await screen.findByRole("dialog", { name: "Make a call" }));
    fireEvent.change(await box.findByRole("combobox", { name: "Number to call" }), { target: { value: "9876543210" } });
    await waitFor(() => expect(box.getByRole("button", { name: "Call now" })).toBeEnabled());
    expect(box.queryByRole("checkbox", { name: /agreed/ })).not.toBeInTheDocument();
  });

  it("lets Escape close the dialog when the number list shows nothing", async () => {
    open("/calls");
    fireEvent.click(await screen.findByRole("button", { name: "Make a call" }, LAZY));
    const to = within(await screen.findByRole("dialog", { name: "Make a call" })).getByRole("combobox", { name: "Number to call" });
    fireEvent.focus(to);
    fireEvent.change(to, { target: { value: "98" } });
    await waitFor(() => expect(to).toHaveAttribute("aria-expanded", "true"));
    expect(fireEvent.keyDown(to, { key: "Escape" })).toBe(false); // closes only the list
    expect(to).toHaveAttribute("aria-expanded", "false");
    expect(fireEvent.keyDown(to, { key: "Escape" })).toBe(true); // left to the dialog
    fireEvent.change(to, { target: { value: "90000 22222" } });
    expect(fireEvent.keyDown(to, { key: "Escape" })).toBe(true); // open, but nothing in it
  });

  it("explains a failed call in plain words: what happened and what to do", async () => {
    mockApi({
      "GET /api/v1/calls/c9": () => json({ ...DETAIL, status: "failed", hangup_cause: "Internal Error From Carrier" }),
      "GET /api/v1/calls/c9/analysis": () => json({ detail: "none" }, 404),
    });
    renderApp("/calls/c9");
    expect(await screen.findByText("The phone network could not connect this call.", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText(/The number may be switched off/)).toBeInTheDocument();
    // Nobody talked, so there is no empty recording or transcript.
    expect(screen.queryByRole("heading", { name: "Transcript" })).not.toBeInTheDocument();
  });

  it("names the rule that stopped a call", async () => {
    mockApi({ "GET /api/v1/calls/c9": () => json({ ...DETAIL, status: "blocked_compliance", blocked_reasons: ["kyc_not_approved"] }) });
    renderApp("/calls/c9");
    expect(await screen.findByText("Your business documents are not approved yet.", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Numbers & compliance" })).toHaveAttribute("href", "/settings/compliance");
  });
});
