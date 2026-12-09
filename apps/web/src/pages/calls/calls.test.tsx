import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { CallAnalysis } from "../../api/analysis";
import type { CallDetail, CallListItem, CallSummary } from "../../api/calls";
import { json, makeMe, mockApi, renderApp } from "../../test/app";

const CALL_ID = "88888888-8888-4888-8888-888888888888";
const AGENT_ID = "22222222-2222-4222-8222-222222222222";

const summary: CallSummary = {
  id: CALL_ID,
  campaign_id: null,
  contact_id: null,
  attempt_no: 1,
  provider: "plivo",
  to_masked: "+91******2573",
  status: "completed",
  outcome: "completed",
  queued_at: "2026-12-02T13:28:24Z",
  answered_at: "2026-12-02T13:28:30Z",
  ended_at: "2026-12-02T13:29:30Z",
  duration_s: 60,
  billed_duration_s: 60,
};

const item: CallListItem = {
  ...summary,
  contact_name: "Ravi",
  campaign_name: null,
  agent_id: AGENT_ID,
  agent_name: "Kavya",
  analysis_outcome: "callback_requested",
  buying_intent: "high",
  sentiment: "positive",
  cost_inr: "7.77",
};
const page = (items: CallListItem[]) => ({ items, total: items.length, page: 1, page_size: 25 });

const field = (name: string, value: unknown, confidence: number | null = 0.8, evidence: { seq: number; quote: string }[] = []) => ({
  name,
  value,
  ai_value: value,
  confidence,
  evidence,
  corrected: false,
});

const analysis: CallAnalysis = {
  status: "done",
  source: "llm",
  model: "claude-opus-5-5",
  prompt_version: "call-analysis/v1",
  analysed_at: "2026-12-02T13:30:00Z",
  error: null,
  fields: [
    field("outcome", "callback_requested", 0.9, [{ seq: 1, quote: "call me tomorrow evening" }]),
    field("buying_intent", "medium", 0.7),
    field("sentiment", "positive"),
    field("engagement", "medium"),
    field("qualification", "needs_review", 0.5),
    field("next_action", "follow_up"),
    field("satisfaction_score", 72, 0.6),
    field("summary", "Wants a callback tomorrow evening.", null),
  ],
  objections: [],
  summary: { short: "Wants a callback tomorrow evening.", customer_requirements: [], key_points: [], next_steps: ["Call back"] },
  dropped_evidence: 0,
  corrections: [],
};

const detail: CallDetail = {
  ...summary,
  agent_version_id: "v1",
  from_e164: "+918031990069",
  to_e164: "+919701692573",
  provider_call_id: "abc",
  provider_request_id: null,
  hangup_cause: "NORMAL_CLEARING",
  hangup_source: "callee",
  cost_amount: "0.50000",
  cost_currency: "INR",
  error: null,
  blocked_reasons: [],
  contact: { id: "c1", name: "Ravi" },
  campaign: null,
  agent: { id: AGENT_ID, name: "Kavya", version_no: 2 },
  events: [
    { from_status: "ringing", to_status: "answered", source: "webhook", reason: "", ignored: false, occurred_at: "2026-12-02T13:28:30Z" },
  ],
  webhooks: [
    { id: "w1", event_type: "hangup", signature_valid: true, received_at: "2026-12-02T13:29:30Z", processed_at: null, process_error: null, payload: {} },
  ],
  recordings: [],
  end_reason: "completed",
  transcript: [{ seq: 0, speaker: "agent", text: "Hello! This is Asha.", language: "en-IN", start_ms: 0, end_ms: 900, interrupted: false }],
  turn_metrics: [],
  usage: [],
  followups: [],
  cost: {
    lines: [
      { key: "telephony", label: "Phone call (Plivo)", detail: "0.01188 USD as charged by the provider", amount_inr: "1.0454", basis: "billed" },
      { key: "tts", label: "Voice / text-to-speech (Sarvam)", detail: "1,200 characters x ₹2.00 per 1,000", amount_inr: "2.4000", basis: "estimate" },
      { key: "hosting", label: "Hosting and phone number (share)", detail: "148 s", amount_inr: "1.0689", basis: "share" },
    ],
    total_inr: "4.51",
    total_usd: "0.0513",
    per_minute_inr: "1.83",
    usd_inr: "88",
    notes: [],
  },
};

const agents = {
  items: [
    {
      id: AGENT_ID,
      name: "Asha",
      description: "",
      languages: ["en-IN"],
      status: "published",
      has_unpublished_changes: false,
      current_version_no: 1,
      created_at: "",
      updated_at: "",
    },
  ],
  next_cursor: null,
};

describe("Calls", () => {
  it("lists calls and places a test call", async () => {
    let posted: unknown;
    mockApi({
      "GET /api/v1/calls": () => json(page([item])),
      "GET /api/v1/agents": () => json(agents),
      "GET /api/v1/phone-numbers": () => json([]),
      "GET /api/v1/test-numbers": () => json([]),
      "POST /api/v1/calls/test": ({ body }) => {
        posted = body;
        return json({ ...summary, status: "initiating" }, 202);
      },
      [`GET /api/v1/calls/${CALL_ID}`]: () => json(detail),
    });
    renderApp("/calls");
    expect(await screen.findByRole("link", { name: "+91******2573" })).toBeInTheDocument();
    expect(screen.getByText("₹7.77")).toBeInTheDocument(); // cost column
    fireEvent.change(await screen.findByLabelText("Call to"), { target: { value: "+919701692573" } });
    fireEvent.click(screen.getByRole("button", { name: "Call now" }));
    await waitFor(() => expect(posted).toEqual({ agent_id: AGENT_ID, to: "+919701692573", phone_number_id: null }));
    expect(await screen.findByRole("heading", { name: /Call to \+91\*{6}2573/ })).toBeInTheDocument();
  });

  it("shows a refusal from the compliance gate", async () => {
    mockApi({
      "GET /api/v1/calls": () => json(page([])),
      "GET /api/v1/agents": () => json(agents),
      "GET /api/v1/phone-numbers": () => json([]),
      "GET /api/v1/test-numbers": () => json([]),
      "POST /api/v1/calls/test": () =>
        json({ error: { code: "not_a_test_number", message: "This number is not in DIAL_ALLOWLIST" } }, 422),
    });
    renderApp("/calls");
    fireEvent.change(await screen.findByLabelText("Call to"), { target: { value: "+919800000000" } });
    fireEvent.click(screen.getByRole("button", { name: "Call now" }));
    expect(await screen.findByText("The call was not placed")).toBeInTheDocument();
  });

  it("adds a test number with consent and puts it in Call to", async () => {
    let added: unknown;
    const numbers: unknown[] = [];
    mockApi({
      "GET /api/v1/calls": () => json(page([])),
      "GET /api/v1/agents": () => json(agents),
      "GET /api/v1/phone-numbers": () => json([]),
      "GET /api/v1/test-numbers": () => json(numbers),
      "POST /api/v1/test-numbers": ({ body }) => {
        added = body;
        const n = { id: "t1", e164: "+919876543210", label: "Ravi", consent_note: "", created_at: "" };
        numbers.push(n);
        return json(n, 201);
      },
    });
    renderApp("/calls");
    fireEvent.change(await screen.findByLabelText("Phone number"), { target: { value: "98765 43210" } });
    fireEvent.change(screen.getByLabelText("Name (optional)"), { target: { value: "Ravi" } });
    const addButton = screen.getByRole("button", { name: "Add test number" });
    expect(addButton).toBeDisabled(); // consent not ticked yet
    fireEvent.click(screen.getByLabelText(/agreed to receive test calls/));
    fireEvent.click(addButton);
    await waitFor(() =>
      expect(added).toEqual({ number: "98765 43210", label: "Ravi", consent_note: "", consent_confirmed: true }),
    );
    expect(await screen.findByText("+919876543210")).toBeInTheDocument();
    expect(screen.getByLabelText("Call to")).toHaveValue("+919876543210");
  });

  it("hides the test call form below manager", async () => {
    mockApi({ "GET /api/v1/calls": () => json(page([])) }, { me: makeMe("viewer") });
    renderApp("/calls");
    expect(await screen.findByText("No calls match")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Call now" })).not.toBeInTheDocument();
  });

  it("shows call detail with transcript, webhooks and later-phase notices", async () => {
    mockApi({
      [`GET /api/v1/calls/${CALL_ID}`]: () => json(detail),
      [`GET /api/v1/calls/${CALL_ID}/analysis`]: () => json({ ...analysis, status: "not_analysed", fields: [] }),
    });
    renderApp(`/calls/${CALL_ID}`);
    expect(await screen.findByText("Hello! This is Asha.")).toBeInTheDocument();
    expect(screen.getByText("Signature valid")).toBeInTheDocument();
    expect(screen.getByText("0.50000 INR")).toBeInTheDocument();
    // Cost: the total in the details and every line in the breakdown.
    expect(screen.getByRole("link", { name: "₹4.51" })).toHaveAttribute("href", "#cost");
    expect(screen.getByRole("heading", { name: "Cost of this call" })).toBeInTheDocument();
    const costTable = within(screen.getByText("Phone call (Plivo)").closest("table") as HTMLElement);
    expect(costTable.getByText("₹2.4000")).toBeInTheDocument();
    expect(costTable.getByText("Billed")).toBeInTheDocument();
    expect(costTable.getByText("Share")).toBeInTheDocument();
    expect(screen.getByText("No recording for this call.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ravi" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Kavya v2" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Analyse now" })).toBeInTheDocument();
  });

  it("opens a call by clicking anywhere on its row", async () => {
    mockApi({
      "GET /api/v1/calls": () => json(page([item])),
      "GET /api/v1/agents": () => json(agents),
      "GET /api/v1/phone-numbers": () => json([]),
      "GET /api/v1/test-numbers": () => json([]),
      [`GET /api/v1/calls/${CALL_ID}`]: () => json(detail),
      [`GET /api/v1/calls/${CALL_ID}/analysis`]: () => json({ ...analysis, status: "not_analysed", fields: [] }),
    });
    renderApp("/calls");
    fireEvent.click(await screen.findByText("₹7.77"));
    expect(await screen.findByRole("heading", { name: "Cost of this call" })).toBeInTheDocument();
  });

  it("shows the AI analysis with evidence and saves a correction", async () => {
    let posted: unknown = null;
    mockApi({
      [`GET /api/v1/calls/${CALL_ID}`]: () => json(detail),
      [`GET /api/v1/calls/${CALL_ID}/analysis`]: () => json(analysis),
      [`POST /api/v1/calls/${CALL_ID}/analysis/corrections`]: ({ body }) => {
        posted = body;
        return json(
          {
            ...analysis,
            fields: analysis.fields.map((f) =>
              f.name === "buying_intent" ? { ...f, value: "high", corrected: true } : f,
            ),
          },
          201,
        );
      },
    });
    renderApp(`/calls/${CALL_ID}`);
    expect(await screen.findByText("AI estimate")).toBeInTheDocument();
    expect(screen.getByText("Callback requested")).toBeInTheDocument();
    expect(screen.getByText(/call me tomorrow evening/)).toBeInTheDocument();
    expect(screen.getByText("confidence 70%")).toBeInTheDocument();
    const [, intentButton] = screen.getAllByRole("button", { name: "Correct" }); // [1] = buying intent
    if (!intentButton) throw new Error("no Correct button for buying intent");
    fireEvent.click(intentButton);
    fireEvent.change(screen.getByLabelText("Correct Buying intent"), { target: { value: "high" } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(posted).toEqual({ field: "buying_intent", value: "high", note: "" }));
    expect(await screen.findByText("Corrected by a person")).toBeInTheDocument();
    expect(screen.getByText("AI said: Medium")).toBeInTheDocument();
  });

  it("hides correction controls from viewers", async () => {
    mockApi(
      {
        [`GET /api/v1/calls/${CALL_ID}`]: () => json(detail),
        [`GET /api/v1/calls/${CALL_ID}/analysis`]: () => json(analysis),
      },
      { me: makeMe("viewer") },
    );
    renderApp(`/calls/${CALL_ID}`);
    expect(await screen.findByText("AI estimate")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Correct" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Analyse again" })).not.toBeInTheDocument();
  });
});

describe("Unbuilt screens and phases", () => {
  it("has no unbuilt screens left in the menu (Phases 0-9 done)", async () => {
    mockApi({ "GET /api/v1/analytics/summary": () => new Response("{}", { status: 500 }) });
    renderApp("/");
    expect(await screen.findByRole("navigation")).toBeInTheDocument();
    expect(screen.queryByTitle(/Not built yet/)).not.toBeInTheDocument();
  });

  it("lists every phase with its status", async () => {
    mockApi({});
    renderApp("/phases");
    expect(await screen.findByRole("heading", { name: "Test by phase" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Telephony (Plivo)" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Voice engine (live conversation)" })).toBeInTheDocument();
    expect(screen.getAllByText("Not started").length).toBeGreaterThan(0); // the release gate and Phase 10
  });
});
