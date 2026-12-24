import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Agent, Catalog } from "../../api/agents";
import { newAgentConfig } from "../../lib/agentDraft";
import { json, mockApi, renderApp } from "../../test/app";
import { saveBrief } from "../home/builderBrief";

const LAZY = { timeout: 10_000 };

const BILLING = {
  plan: { code: "trial", name: "Free", minutes_per_month: 10, max_concurrent_calls: 2, max_agents: 1, max_seats: 3, price_inr_month: "0" },
  status: "trialing", provider: "manual", self_serve: false, payments_enabled: false, paid_until: null, period_start: "2026-12-01", period_end: "2026-12-31",
  minutes: { used: 0, limit: 100 }, concurrent_calls: { used: 0, limit: 2 }, agents: { used: 0, limit: 2 }, seats: { used: 1, limit: 3 },
  blocked: null, blocked_message: null, usage: [], daily_minutes: [], aggregated_at: null,
};

const QUESTIONS = {
  agent_name: "Kavya",
  role: "IT Solutions Sales Agent",
  business_placeholder: "e.g. Web and AI projects",
  next_step_options: ["Book a meeting", "Send details on WhatsApp"],
  collect_options: ["Project type", "Budget", "Deadline"],
  objection: "too expensive",
  objection_options: ["Explain value", "Suggest a smaller first phase"],
  never_say_options: ["Never quote a final price"],
};

const CATALOG: Catalog = {
  languages: [
    { code: "en-IN", label: "English" },
    { code: "te-IN", label: "Telugu" },
    { code: "hi-IN", label: "Hindi" },
  ],
  audio_formats: [{ code: "mulaw_8k", label: "μ-law" }],
  stt: [{ provider: "sarvam", model: "saaras:v4", label: "Saaras" }],
  llm: [{ provider: "anthropic", model: "claude-haiku-5-5", label: "Haiku" }],
  tts: [{ provider: "sarvam", model: "bulbul:v4-flash", label: "Bulbul" }],
  voices: { "bulbul:v4-flash": { "en-IN": ["anushka"], "te-IN": ["anushka"], "hi-IN": ["anushka"] } },
  test_chat_providers: ["anthropic"],
};

const AGENT: Agent = {
  id: "a1",
  name: "Kavya",
  description: "Qualifies Instagram enquiries",
  languages: ["te-IN", "en-IN"],
  status: "draft",
  has_unpublished_changes: true,
  current_version_no: null,
  created_at: "2026-12-08T10:00:00Z",
  updated_at: "2026-12-08T10:00:00Z",
  config: {
    ...newAgentConfig(CATALOG),
    languages: ["te-IN", "en-IN"],
    greeting: "హలో అండి, నేను Kavya.",
    conversation_rules: ["Never quote a final price."],
    call_flow: [{ label: "Qualify", instructions: "Ask the budget.", move_on_when: "known" }],
    capture_fields: [{ key: "budget", label: "Budget", hint: "", kind: "number", choices: [], required: true }],
  },
  draft_revision: 3,
  current_version: null,
  publish_problems: [],
};


describe("agent builder", () => {
  it("goes from a brief on the home page through five questions to a new draft", async () => {
    const calls: Record<string, unknown> = {};
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/analytics/summary": () => json({ error: { code: "x", message: "skip" } }, 500),
      "POST /api/v1/agent-builder/questions": ({ body }) => {
        calls.questions = body;
        return json(QUESTIONS);
      },
      "POST /api/v1/agent-builder/build": ({ body }) => {
        calls.build = body;
        const day = { open: true, start: "10:00", end: "20:00" };
        return json({ agent: AGENT, model: "claude-sonnet-5-5", calendar_hours: [day, day, day, day, day, day, { ...day, open: false }] }, 201);
      },
      "GET /api/v1/agents/a1": () => json(AGENT),
      "GET /api/v1/agents/catalog": () => json(CATALOG),
    });
    const { router } = renderApp("/");
    const box = await screen.findByLabelText("Describe the agent", {}, LAZY);
    fireEvent.change(box, { target: { value: "Call Instagram enquiries and book a Google Meet" } });
    fireEvent.change(screen.getByLabelText("Call language"), { target: { value: "te-IN" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("heading", { name: "What's the business, and what does it offer?" }, LAZY)).toBeInTheDocument();
    expect(calls.questions).toMatchObject({ language: "te-IN", natural_spoken: true, mode: "bulk", ui_language: "en" });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(await screen.findByLabelText("Book a meeting"));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    // The suggested details come pre-ticked; untick one.
    const details = screen.getByRole("group", { name: "What details should the agent collect on each call?" });
    fireEvent.click(within(details).getByRole("button", { name: "Deadline" }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("heading", { name: "How should the agent answer “too expensive”?" })).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Explain value"));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Never quote a final price" }));
    fireEvent.click(screen.getByRole("button", { name: "Build my agent" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/agents/a1"), LAZY);
    expect(calls.build).toMatchObject({
      brief: "Call Instagram enquiries and book a Google Meet",
      language: "te-IN",
      answers: {
        next_step: "Book a meeting",
        collect: ["Project type", "Budget"],
        objection: "too expensive",
        objection_response: "Explain value",
        never_say: ["Never quote a final price"],
      },
    });
    expect(router.state.location.search).toContain("tab=flow");
    expect(screen.getByText(/^Booking hours in your calendar are now: Mon–Sat 10:00/)).toBeInTheDocument();
  });

  it("warns when the agent says other opening hours than the calendar, without blocking", async () => {
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/agents/a1": () =>
        json({ ...AGENT, publish_problems: [], hours_differ: [{ days: [0, 1, 2, 3, 4, 5], agent: "10:00-20:00", calendar: "09:00-18:00" }, { days: [6], agent: "10:00-13:00", calendar: "" }] }),
      "GET /api/v1/agents/catalog": () => json(CATALOG),
    });
    renderApp("/agents/a1?tab=overview");
    expect(await screen.findByText("The agent and your calendar have different opening hours", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByText(/^Mon–Sat: the agent says 10:00/)).toBeInTheDocument();
    expect(screen.getByText(/^Sun: .* the calendar says closed$/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open booking hours" })).toHaveAttribute("href", "/calendar?hours=1");
    expect(screen.getByRole("button", { name: "Publish" })).toBeEnabled();
  });

  it("changes the agent by chat: shows the change, applies it as a draft update, and can undo", async () => {
    const patches: unknown[] = [];
    let current = AGENT;
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/agents/a1": () => json(current),
      "GET /api/v1/agents/catalog": () => json(CATALOG),
      "POST /api/v1/agents/a1/assistant": () =>
        json({
          reply: "Added a rule about discounts.",
          proposal: {
            name: null,
            config: { conversation_rules: ["Never quote a final price.", "Never offer discounts."] },
            changed: ["conversation_rules"],
            before: { conversation_rules: ["Never quote a final price."] },
            base_revision: 3,
          },
        }),
      "PATCH /api/v1/agents/a1": ({ body }) => {
        patches.push(body);
        const b = body as { config: Partial<Agent["config"]> };
        current = { ...current, config: { ...current.config, ...b.config }, draft_revision: current.draft_revision + 1 };
        return json(current);
      },
    });
    renderApp("/agents/a1");
    fireEvent.click(await screen.findByRole("button", { name: "Edit with AI" }, LAZY));
    const input = await screen.findByLabelText("Your request");
    fireEvent.change(input, { target: { value: "never offer discounts" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Added a rule about discounts.")).toBeInTheDocument();
    expect(screen.getAllByText("Conversation rules").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText("Applied to the draft")).toBeInTheDocument();
    expect(patches[0]).toEqual({
      config: { conversation_rules: ["Never quote a final price.", "Never offer discounts."] },
      expected_revision: 3,
    });
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Undone")).toBeInTheDocument();
    expect(patches[1]).toEqual({ config: { conversation_rules: ["Never quote a final price."] }, expected_revision: 4 });
  });

  it("warns when the greeting is not in the opening language, and offers to rewrite it", async () => {
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "GET /api/v1/agents/a1": () => json({ ...AGENT, config: { ...AGENT.config, languages: ["en-IN", "te-IN"] } }),
      "GET /api/v1/agents/catalog": () => json(CATALOG),
    });
    renderApp("/agents/a1?tab=voice");
    expect((await screen.findAllByText("The greeting is not written in English", {}, LAZY)).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Rewrite it in English with AI" }));
    expect(await screen.findByLabelText("Your request")).toHaveValue("Rewrite the greeting in English. Keep its meaning.");
    fireEvent.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByRole("dialog", { name: /Publish/ })).toHaveTextContent("The greeting is not written in English");
  });

  it("shows no green 'all set' on the overview while the greeting warning is there", async () => {
    mockApi({ "GET /api/v1/billing": () => json(BILLING), "GET /api/v1/agents/catalog": () => json(CATALOG), "GET /api/v1/agents/a1": () => json({ ...AGENT, config: { ...AGENT.config, languages: ["en-IN"] } }) });
    renderApp("/agents/a1");
    expect((await screen.findAllByText("The greeting is not written in English", {}, LAZY)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/^All set/)).not.toBeInTheDocument();
  });

  it("offers no second agent on a full plan, and says why when asked for one", async () => {
    const full = { ...BILLING, agents: { used: 1, limit: 1 } };
    mockApi({
      "GET /api/v1/billing": () => json(full),
      "GET /api/v1/agents": () => json({ items: [AGENT], next_cursor: null }),
    });
    const { unmount } = renderApp("/?build=1");
    expect(await screen.findByText("Your plan has 1 agent, and it is in use", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/billing?tab=plans");
    expect(screen.queryByLabelText("Describe the agent")).not.toBeInTheDocument();
    unmount();
  });

  it("says on a full plan that there is no room before the first question", async () => {
    const calls = mockApi({
      "GET /api/v1/billing": () => json({ ...BILLING, agents: { used: 1, limit: 1 } }),
      "GET /api/v1/agents/catalog": () => json(CATALOG),
      "GET /api/v1/agents": () => json({ items: [AGENT], next_cursor: null }),
    });
    const { router } = renderApp("/agents/new");
    expect(await screen.findByText("Your plan has 1 agent, and it is in use", {}, LAZY)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/billing?tab=plans");
    expect(screen.queryByRole("button", { name: "Next" })).not.toBeInTheDocument();

    saveBrief({ brief: "Call my list and book visits", language: "en-IN", natural_spoken: true, mode: "bulk" });
    await act(() => router.navigate("/agents/build"));
    expect(await screen.findByText("Your plan has 1 agent, and it is in use", {}, LAZY)).toBeInTheDocument();
    expect(calls.mock.calls.some(([url]) => String(url).includes("agent-builder"))).toBe(false);
  });

  it("explains only what is on the page when the plan is full", async () => {
    mockApi({
      "GET /api/v1/billing": () => json({ ...BILLING, agents: { used: 1, limit: 1 } }),
      "GET /api/v1/agents": () => json({ items: [AGENT], next_cursor: null }),
    });
    renderApp("/?tour=1");
    expect(await screen.findByRole("heading", { name: "Welcome to Vakta" }, LAZY)).toBeInTheDocument();
    expect(screen.queryByText("Describe the job")).not.toBeInTheDocument();
  });

  it("shows the plan message, not the questions, when the api says the plan is full", async () => {
    mockApi({
      "GET /api/v1/billing": () => json(BILLING),
      "POST /api/v1/agent-builder/questions": () => json({ error: { code: "plan_limit_agents", message: "Your plan allows 1 agent." } }, 402),
    });
    renderApp("/");
    fireEvent.change(await screen.findByLabelText("Describe the agent", {}, LAZY), { target: { value: "Call Instagram enquiries and book a meeting" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText(/Your plan allows 1 agent/, {}, LAZY)).toBeInTheDocument();
  });

  it("fills a sample name in the test chat and speaks no computer language", async () => {
    mockApi({
      "GET /api/v1/agents/a1": () => json({ ...AGENT, config: { ...AGENT.config, greeting: "Hi {{name}}, this is Kavya." } }),
      "GET /api/v1/agents/a1/versions": () => json({ items: [], next_cursor: null }),
      "POST /api/v1/agents/a1/test/chat": () =>
        json({ reply: "Sure.", retrieved: [], retrieval_error: null, usage: { input_tokens: 1200, output_tokens: 30, cache_read_tokens: 900 }, credits: 0.1, latency_ms: 1240 }),
    });
    renderApp("/agents/a1/test");
    expect(await screen.findByText("Hi Ravi, this is Kavya.", {}, LAZY)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "Hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/Answered in 1.2 seconds/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/token|cached/i);
  });

  it("links to the page that gets a number when a phone test can't be made", async () => {
    mockApi({
      "GET /api/v1/agents/a1": () => json(AGENT),
      "GET /api/v1/agents/a1/versions": () => json({ items: [], next_cursor: null }),
      "GET /api/v1/phone-numbers": () => json([]),
      "GET /api/v1/test-numbers": () => json([]),
      "GET /api/v1/agents": () => json({ items: [{ ...AGENT, status: "published", current_version_no: 1 }], next_cursor: null }),
    });
    renderApp("/agents/a1/test");
    fireEvent.click(await screen.findByRole("radio", { name: "Phone call" }, LAZY));
    expect(await screen.findByRole("link", { name: "Open Numbers & compliance" })).toHaveAttribute("href", "/settings/compliance");
  });
});
