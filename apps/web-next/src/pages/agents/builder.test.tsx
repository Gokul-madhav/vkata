import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Agent, Catalog } from "../../api/agents";
import { newAgentConfig } from "../../lib/agentDraft";
import { json, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 4000 };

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
        return json({ agent: AGENT, model: "claude-sonnet-5-5" }, 201);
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
});
