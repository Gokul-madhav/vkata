import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Campaign, Preflight } from "../../api/campaigns";
import type { ComplianceProfile, ComplianceReference, PhoneNumber } from "../../api/compliance";
import { json, makeMe, mockApi, renderApp } from "../../test/app";

const CAMPAIGN_ID = "66666666-6666-4666-8666-666666666666";
const AGENT_ID = "22222222-2222-4222-8222-222222222222";
const NUMBER_ID = "77777777-7777-4777-8777-777777777777";

const progress = { total: 0, queued: 0, active: 0, done: 0, blocked: 0, cancelled: 0, outcomes: {}, calls_in_flight: 0 };

function makeCampaign(overrides: Partial<Campaign> = {}): Campaign {
  return {
    id: CAMPAIGN_ID,
    name: "Diwali site visits",
    description: "",
    status: "draft",
    call_category: "service",
    content_category: null,
    agent_id: AGENT_ID,
    agent_name: "Asha",
    agent_version_no: 1,
    agent_version_id: "v1",
    phone_number_id: NUMBER_ID,
    phone_number: "+911601234567",
    audience: { all: false, tags: ["site-visit"] },
    timezone: "Asia/Kolkata",
    window_start: "10:00:00",
    window_end: "19:00:00",
    weekdays: [0, 1, 2, 3, 4, 5],
    max_concurrent: 2,
    max_attempts: 2,
    retry_interval_min: 60,
    retry_on: ["busy", "no_answer"],
    priority: 0,
    progress,
    start_at: null,
    launched_at: null,
    stopped_at: null,
    completed_at: null,
    created_at: "2026-11-29T09:00:00Z",
    updated_at: "2026-11-29T09:00:00Z",
    ...overrides,
  };
}

const reference: ComplianceReference = {
  content_categories: [{ key: "real_estate", code: 2, label: "Real estate" }],
  series: { "140": ["promotional"], "1601": ["service", "transactional"] },
  reasons: { no_valid_consent: "No valid consent for this call type", kyc_not_approved: "KYC is not approved" },
  platform_window: { start: "09:00", end: "21:00" },
  consent_validity: { promotional_days: 180, service_days: 7, transactional_minutes: 30 },
  allow_landline_commercial: true,
  require_dlt_consent_registration: true,
  dnd_mode: "fail_closed",
};

const number: PhoneNumber = {
  id: NUMBER_ID,
  e164: "+911601234567",
  label: "Sales",
  provider: "fake",
  series: "1601",
  allowed_categories: ["service", "transactional"],
  dlt_header_status: "not_required",
  a2p_declared: true,
  status: "active",
  created_at: "2026-11-29T09:00:00Z",
};

const readyPreflight: Preflight = {
  ready: true,
  campaign_reasons: [],
  audience_total: 10,
  audience_checked: 10,
  callable_now: 8,
  blocked: { no_valid_consent: 2 },
  temporary: [],
  window: { start: "10:00", end: "19:00" },
};

describe("campaign list", () => {
  it("lists campaigns with status and progress", async () => {
    mockApi({
      "GET /api/v1/campaigns": () =>
        json({
          items: [makeCampaign({ status: "running", progress: { ...progress, total: 10, done: 4, calls_in_flight: 2 } })],
          next_cursor: null,
        }),
    });
    renderApp("/campaigns");
    expect(await screen.findByRole("link", { name: "Diwali site visits" })).toBeInTheDocument();
    expect(screen.getByText("Running", { selector: "span.rounded-full" })).toBeInTheDocument();
    expect(screen.getByText(/4 of 10 contacts finished · 2 on a call now/)).toBeInTheDocument();
  });
});

describe("campaign form", () => {
  it("creates a draft with only published agents offered", async () => {
    let sent: Record<string, unknown> | null = null;
    mockApi({
      "GET /api/v1/agents": () =>
        json({
          items: [
            { id: AGENT_ID, name: "Asha", status: "published", current_version_no: 3, languages: ["en-IN"] },
            { id: "draft-agent", name: "Unfinished", status: "draft", current_version_no: null, languages: ["en-IN"] },
          ],
          next_cursor: null,
        }),
      "GET /api/v1/phone-numbers": () => json([number]),
      "GET /api/v1/contacts/tags": () => json([{ tag: "site-visit", count: 10 }]),
      "GET /api/v1/compliance/reference": () => json(reference),
      "POST /api/v1/campaigns": ({ body }) => {
        sent = body as Record<string, unknown>;
        return json(makeCampaign(), 201);
      },
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}`]: () => json(makeCampaign()),
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}/preflight`]: () => json(readyPreflight),
    });
    renderApp("/campaigns/new");
    const agent = await screen.findByLabelText("Agent");
    await waitFor(() => expect(within(agent).getAllByRole("option")).toHaveLength(2));
    expect(within(agent).queryByText(/Unfinished/)).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Campaign name"), { target: { value: "Diwali site visits" } });
    fireEvent.change(agent, { target: { value: AGENT_ID } });
    fireEvent.change(screen.getByLabelText("Calling number"), { target: { value: NUMBER_ID } });
    fireEvent.click(await screen.findByLabelText(/site-visit/));
    // A 1601 number can't make promotional calls: the form says so before the server does.
    fireEvent.change(screen.getByLabelText("Call type"), { target: { value: "promotional" } });
    expect(screen.getByText("This number cannot make promotional calls.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Call type"), { target: { value: "service" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as draft" }));

    expect(await screen.findByRole("heading", { name: "Diwali site visits" })).toBeInTheDocument();
    expect(sent).toMatchObject({
      name: "Diwali site visits",
      agent_id: AGENT_ID,
      phone_number_id: NUMBER_ID,
      call_category: "service",
      audience: { all: false, tags: ["site-visit"] },
    });
  });
});

describe("campaign detail", () => {
  it("shows readiness and starts once with an idempotency key", async () => {
    const keys: (string | null)[] = [];
    mockApi({
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}`]: () => json(makeCampaign()),
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}/preflight`]: () => json(readyPreflight),
      "GET /api/v1/compliance/reference": () => json(reference),
      [`POST /api/v1/campaigns/${CAMPAIGN_ID}/start`]: ({ headers }) => {
        keys.push(headers.get("Idempotency-Key"));
        return json({ campaign: makeCampaign({ status: "running" }), jobs_created: 8 });
      },
    });
    renderApp(`/campaigns/${CAMPAIGN_ID}`);
    expect(await screen.findByText(/8 of 10 contacts can be called now/)).toBeInTheDocument();
    expect(await screen.findByText("No valid consent for this call type")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start now" }));
    expect(await screen.findByRole("button", { name: "Pause" })).toBeInTheDocument();
    expect(keys).toHaveLength(1);
    expect(keys[0]).toMatch(/^[0-9a-f]{32}$/);
  });

  it("lists every blocker when the server refuses to start", async () => {
    mockApi({
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}`]: () => json(makeCampaign()),
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}/preflight`]: () => json(readyPreflight),
      "GET /api/v1/compliance/reference": () => json(reference),
      [`POST /api/v1/campaigns/${CAMPAIGN_ID}/start`]: () =>
        json(
          {
            error: {
              code: "campaign_not_ready",
              message: "This campaign cannot start yet.",
              details: { reasons: [{ code: "kyc_not_approved", message: "KYC is not approved" }] },
            },
          },
          422,
        ),
    });
    renderApp(`/campaigns/${CAMPAIGN_ID}`);
    fireEvent.click(await screen.findByRole("button", { name: "Start now" }));
    expect(await screen.findByText("KYC is not approved")).toBeInTheDocument();
    expect(screen.getByText("This campaign cannot start yet.")).toBeInTheDocument();
  });

  it("pauses a running campaign and asks before stopping", async () => {
    const actions: string[] = [];
    mockApi({
      [`GET /api/v1/campaigns/${CAMPAIGN_ID}`]: () => json(makeCampaign({ status: "running" })),
      [`POST /api/v1/campaigns/${CAMPAIGN_ID}/pause`]: () => {
        actions.push("pause");
        return json(makeCampaign({ status: "paused" }));
      },
      [`POST /api/v1/campaigns/${CAMPAIGN_ID}/stop`]: () => {
        actions.push("stop");
        return json(makeCampaign({ status: "stopped" }));
      },
    });
    renderApp(`/campaigns/${CAMPAIGN_ID}`);
    fireEvent.click(await screen.findByRole("button", { name: "Pause" }));
    expect(await screen.findByRole("button", { name: "Resume" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(actions).toEqual(["pause"]);
    fireEvent.click(screen.getByRole("button", { name: "Yes, stop for good" }));
    await waitFor(() => expect(actions).toEqual(["pause", "stop"]));
    expect(await screen.findByRole("button", { name: "Delete" })).toBeInTheDocument();
  });

  it("viewers see progress but no controls", async () => {
    mockApi(
      { [`GET /api/v1/campaigns/${CAMPAIGN_ID}`]: () => json(makeCampaign({ status: "running" })) },
      { me: makeMe("viewer") },
    );
    renderApp(`/campaigns/${CAMPAIGN_ID}`);
    expect(await screen.findByText("Progress")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pause" })).not.toBeInTheDocument();
  });
});

describe("compliance settings", () => {
  const profile: ComplianceProfile = {
    kyc_status: "approved",
    kyc_document_type: "gst",
    kyc_reference: "29ABCDE1234F1Z5",
    a2p_declaration_status: "confirmed",
    a2p_declared_at: "2026-11-01",
    a2p_declaration_ref: "OP-123",
    dlt_pe_id: null,
    dlt_tm_id: null,
    is_bfsi: false,
    bfsi_regulator: null,
    calling_window_start: null,
    calling_window_end: null,
    updated_at: "2026-11-29T09:00:00Z",
  };

  it("saves the profile and adds a calling number", async () => {
    let saved: Record<string, unknown> | null = null;
    let added: unknown = null;
    mockApi({
      "GET /api/v1/compliance/profile": () => json(profile),
      "PUT /api/v1/compliance/profile": ({ body }) => {
        saved = body as Record<string, unknown>;
        return json({ ...profile, ...(body as object), updated_at: "2026-11-30T09:00:00Z" });
      },
      "GET /api/v1/compliance/reference": () => json(reference),
      "GET /api/v1/phone-numbers": () => json([number]),
      "POST /api/v1/phone-numbers": ({ body }) => {
        added = body;
        return json(number, 201);
      },
      "GET /api/v1/suppressions": () => json({ items: [], next_cursor: null }),
    });
    renderApp("/settings/compliance");
    expect(await screen.findByText("+911601234567")).toBeInTheDocument();
    expect(screen.getByText(/Calls only between 09:00 and 21:00/)).toBeInTheDocument();

    fireEvent.change(await screen.findByLabelText("DLT Principal Entity ID"), { target: { value: "1101234" } });
    fireEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(saved).toMatchObject({ dlt_pe_id: "1101234", a2p_declared_at: "2026-11-01" }));
    expect(saved).not.toHaveProperty("updated_at");

    const form = screen.getByRole("form", { name: "Add a calling number" });
    fireEvent.change(within(form).getByLabelText("Number"), { target: { value: "1601999999" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add number" }));
    await waitFor(() => expect(added).toMatchObject({ number: "1601999999", a2p_declared: false }));
  });

  it("is read-only for managers except the do-not-call list", async () => {
    mockApi(
      {
        "GET /api/v1/compliance/profile": () => json(profile),
        "GET /api/v1/compliance/reference": () => json(reference),
        "GET /api/v1/phone-numbers": () => json([number]),
        "GET /api/v1/suppressions": () => json({ items: [], next_cursor: null }),
      },
      { me: makeMe("manager") },
    );
    renderApp("/settings/compliance");
    expect(await screen.findByText("Only admins can change the compliance profile.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Add a calling number" })).not.toBeInTheDocument();
    expect(screen.getByRole("form", { name: "Add to do-not-call list" })).toBeInTheDocument();
  });
});
