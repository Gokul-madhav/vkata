import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Agent, AgentConfig, Catalog, KnowledgeDoc } from "../../api/agents";
import { json, makeMe, mockApi, renderApp } from "../../test/app";

const AGENT_ID = "22222222-2222-4222-8222-222222222222";
const VERSION_ID = "33333333-3333-4333-8333-333333333333";

const catalog: Catalog = {
  languages: [
    { code: "en-IN", label: "English (India)" },
    { code: "hi-IN", label: "Hindi" },
    { code: "te-IN", label: "Telugu" },
  ],
  audio_formats: [
    { code: "mulaw_8k", label: "Phone (8 kHz)" },
    { code: "l16_16k", label: "Wideband (16 kHz)" },
  ],
  stt: [{ provider: "sarvam", model: "saaras:v4", label: "Sarvam Saaras v4" }],
  llm: [
    { provider: "anthropic", model: "claude-haiku-5-5", label: "Claude Haiku 5.5" },
    { provider: "sarvam", model: "sarvam-105b", label: "Sarvam 105B" },
  ],
  tts: [{ provider: "sarvam", model: "bulbul:v4-flash", label: "Sarvam Bulbul v4" }],
  voices: {
    "bulbul:v4-flash": {
      "en-IN": ["simran_en_conversation"],
      "hi-IN": ["ritu_hi_conversation"],
      "te-IN": ["kavitha_te_conversation"],
    },
  },
  test_chat_providers: ["anthropic"],
};

const config: AgentConfig = {
  description: "Site visits for Greenleaf Towers",
  personality: "Warm",
  communication_style: "Short sentences",
  primary_objective: "Book a site visit",
  system_instructions: "",
  languages: ["en-IN"],
  voices: { "en-IN": "simran_en_conversation" },
  speaking_speed: 1,
  audio_format: "mulaw_8k",
  greeting: "Hi, this is Asha from Greenleaf Homes.",
  conversation_rules: [],
  business_info: "",
  objection_handling: [],
  closing_instructions: "",
  end_call_conditions: [],
  handoff: { enabled: false, rules: "", transfer_number: null },
  max_call_duration_s: 300,
  silence_timeout_s: 8,
  silence_reprompts: 1,
  ai_disclosure_line: "This is an AI assistant.",
  recording_disclosure_line: "This call may be recorded.",
  providers: {
    stt: { provider: "sarvam", model: "saaras:v4" },
    llm: { provider: "anthropic", model: "claude-haiku-5-5" },
    tts: { provider: "sarvam", model: "bulbul:v4-flash" },
  },
};

const version = {
  id: VERSION_ID,
  version_no: 1,
  name: "Asha",
  languages: ["en-IN"],
  llm_model: "claude-haiku-5-5",
  prompt_template_version: "agent-prompt/v1",
  note: "First version",
  published_at: "2026-11-29T10:00:00Z",
  published_by: "u1",
};

function makeAgent(overrides: Partial<Agent> = {}): Agent {
  return {
    id: AGENT_ID,
    name: "Asha",
    description: config.description,
    languages: ["en-IN"],
    status: "draft",
    has_unpublished_changes: true,
    current_version_no: null,
    created_at: "2026-11-29T09:00:00Z",
    updated_at: "2026-11-29T09:00:00Z",
    config,
    draft_revision: 1,
    current_version: null,
    publish_problems: [],
    ...overrides,
  };
}

const doc = (overrides: Partial<KnowledgeDoc> = {}): KnowledgeDoc => ({
  id: "d1",
  agent_id: AGENT_ID,
  kind: "file",
  title: "Price list.pdf",
  filename: "Price list.pdf",
  mime: "application/pdf",
  size_bytes: 20480,
  faq_question: null,
  faq_answer: null,
  status: "ready",
  error: null,
  chunk_count: 3,
  processed_at: "2026-11-29T09:05:00Z",
  created_at: "2026-11-29T09:04:00Z",
  updated_at: "2026-11-29T09:05:00Z",
  ...overrides,
});

const base = {
  "GET /api/v1/agents/catalog": () => json(catalog),
  [`GET /api/v1/agents/${AGENT_ID}/versions`]: () => json({ items: [], next_cursor: null }),
  [`GET /api/v1/agents/${AGENT_ID}/knowledge`]: () => json({ items: [], next_cursor: null }),
};

describe("Agents", () => {
  it("lists agents with their publish status", async () => {
    mockApi({
      ...base,
      "GET /api/v1/agents": () =>
        json({
          items: [
            makeAgent(),
            { ...makeAgent({ id: "a2", name: "Ravi", status: "published", current_version_no: 2 }), has_unpublished_changes: false },
          ],
          next_cursor: null,
        }),
    });
    renderApp("/agents");
    const asha = (await screen.findByRole("link", { name: "Asha" })).closest("tr");
    expect(asha && within(asha).getByText("Draft")).toBeInTheDocument();
    const ravi = screen.getByRole("link", { name: "Ravi" }).closest("tr");
    expect(ravi && within(ravi).getByText("v2")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "New agent" })).toBeInTheDocument();
  });

  it("hides creation from viewers", async () => {
    mockApi({ ...base, "GET /api/v1/agents": () => json({ items: [], next_cursor: null }) }, { me: makeMe("viewer") });
    renderApp("/agents");
    expect(await screen.findByText("No agents yet")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /New agent|Create your first agent/ })).toBeNull();
  });

  it("creates an agent through the wizard", async () => {
    const posted: unknown[] = [];
    mockApi({
      ...base,
      "POST /api/v1/agents": (req) => {
        posted.push(req.body);
        return json(makeAgent(), 201);
      },
      [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()),
    });
    const { router } = renderApp("/agents/new");
    fireEvent.change(await screen.findByLabelText("Agent name"), { target: { value: "Asha" } });
    fireEvent.change(screen.getByLabelText("Primary objective"), { target: { value: "Book a site visit" } });
    for (let i = 0; i < 5; i++) fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));

    expect(await screen.findByText(/Agent created as a draft/)).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/agents/${AGENT_ID}`);
    const body = posted[0] as { name: string; config: AgentConfig };
    expect(body.name).toBe("Asha");
    expect(body.config.primary_objective).toBe("Book a site visit");
    // The default voice for the default language is filled in from the catalog.
    expect(body.config.voices).toEqual({ "en-IN": "simran_en_conversation" });
    expect(body.config.providers.llm).toEqual({ provider: "anthropic", model: "claude-haiku-5-5" });
  });

  it("saves the draft with its revision and publishes it", async () => {
    let agent = makeAgent();
    const calls: { method: string; body: unknown }[] = [];
    mockApi({
      ...base,
      [`GET /api/v1/agents/${AGENT_ID}`]: () => json(agent),
      [`PATCH /api/v1/agents/${AGENT_ID}`]: (req) => {
        calls.push(req);
        agent = makeAgent({ config: { ...config, personality: "Cheerful" }, draft_revision: 2 });
        return json(agent);
      },
      [`POST /api/v1/agents/${AGENT_ID}/publish`]: (req) => {
        calls.push(req);
        agent = makeAgent({ ...agent, status: "published", has_unpublished_changes: false, current_version_no: 1, current_version: version });
        return json(agent, 201);
      },
    });
    renderApp(`/agents/${AGENT_ID}?tab=persona`);
    fireEvent.change(await screen.findByLabelText("Personality"), { target: { value: "Cheerful" } });
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    // Publishing is blocked until the edit is saved.
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
    expect(calls[0]).toMatchObject({ method: "PATCH", body: { expected_revision: 1, config: { personality: "Cheerful" } } });

    fireEvent.click(screen.getByRole("button", { name: "Publish" }));
    fireEvent.change(screen.getByLabelText("What changed? (optional)"), { target: { value: "Friendlier" } });
    fireEvent.click(within(screen.getByRole("heading", { name: "Publish version 1" }).parentElement as HTMLElement).getByRole("button", { name: "Publish" }));
    expect(await screen.findByText("v1 live")).toBeInTheDocument();
    expect(calls[1]).toMatchObject({ method: "POST", body: { note: "Friendlier" } });
  });

  it("explains a save conflict", async () => {
    mockApi({
      ...base,
      [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()),
      [`PATCH /api/v1/agents/${AGENT_ID}`]: () =>
        json({ error: { code: "draft_conflict", message: "The draft changed." } }, 409),
    });
    renderApp(`/agents/${AGENT_ID}?tab=persona`);
    fireEvent.change(await screen.findByLabelText("Personality"), { target: { value: "Cheerful" } });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText(/Someone else changed this agent/)).toBeInTheDocument();
  });

  it("lists what blocks publishing", async () => {
    mockApi({
      ...base,
      [`GET /api/v1/agents/${AGENT_ID}`]: () =>
        json(makeAgent({ publish_problems: ["The AI-identity disclosure line is required."] })),
    });
    renderApp(`/agents/${AGENT_ID}`);
    fireEvent.click(await screen.findByRole("button", { name: "Publish" }));
    expect(await screen.findByText("Fix these first")).toBeInTheDocument();
    expect(screen.getAllByText("The AI-identity disclosure line is required.").length).toBeGreaterThan(0);
  });

  it("is read-only for viewers", async () => {
    mockApi({ ...base, [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()) }, { me: makeMe("viewer") });
    renderApp(`/agents/${AGENT_ID}?tab=persona`);
    expect(await screen.findByLabelText("Personality")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
  });
});

describe("Test console", () => {
  it("chats with the agent and shows the knowledge it was given", async () => {
    const sent: unknown[] = [];
    mockApi({
      ...base,
      [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()),
      [`POST /api/v1/agents/${AGENT_ID}/test/chat`]: (req) => {
        sent.push(req.body);
        return json({
          reply: "A 2BHK starts at 85 lakh.",
          stop_reason: "end_turn",
          model: "claude-haiku-5-5",
          prompt_template_version: "agent-prompt/v1",
          version_no: null,
          retrieved: [
            { chunk_id: "c1", document_id: "d1", document_title: "Price list.pdf", seq: 0, content: "2BHK: 85 lakh onwards", score: 0.81, used: true },
            { chunk_id: "c2", document_id: "d2", document_title: "Amenities", seq: 2, content: "Pool and gym", score: 0.12, used: false },
          ],
          retrieval_error: null,
          usage: { input_tokens: 900, output_tokens: 20, cache_read_tokens: 0 },
          latency_ms: 640,
        });
      },
    });
    renderApp(`/agents/${AGENT_ID}/test`);
    expect(await screen.findByText("Hi, this is Asha from Greenleaf Homes.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Your message"), { target: { value: "How much is a 2BHK?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("A 2BHK starts at 85 lakh.")).toBeInTheDocument();
    expect(screen.getByText(/Price list.pdf · part 1 · match 0.81 · given to the AI/)).toBeInTheDocument();
    expect(screen.getByText(/below threshold, not used/)).toBeInTheDocument();
    expect(sent[0]).toEqual({ messages: [{ role: "user", content: "How much is a 2BHK?" }], version_id: null });
  });
});

describe("Voice test", () => {
  it("asks for a ticket for the draft and explains a blocked microphone", async () => {
    const sent: unknown[] = [];
    mockApi({
      ...base,
      [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()),
      [`POST /api/v1/agents/${AGENT_ID}/test/voice-session`]: (req) => {
        sent.push(req.body);
        return json({ ws_url: "ws://localhost:8001", ticket: "t".repeat(43), expires_in_s: 60 });
      },
    });
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: () => Promise.reject(new DOMException("denied", "NotAllowedError")) },
    });
    renderApp(`/agents/${AGENT_ID}/test`);
    fireEvent.click(await screen.findByRole("radio", { name: "Voice" }));
    expect(screen.getByText(/Nothing is dialled or\s+saved/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start voice call" }));
    expect(await screen.findByText(/Microphone access was blocked/)).toBeInTheDocument();
    expect(sent).toEqual([{ version_id: null }]);
    expect(screen.getByRole("button", { name: "Start voice call" })).toBeEnabled();
  });
});

describe("Knowledge panel", () => {
  it("uploads a file, adds an FAQ and shows document status", async () => {
    let docs: KnowledgeDoc[] = [doc({ id: "d0", title: "Old brochure.pdf", status: "failed", error: "This PDF has no text." })];
    const calls: { method: string; path: string; body: unknown }[] = [];
    mockApi({
      ...base,
      [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()),
      [`GET /api/v1/agents/${AGENT_ID}/knowledge`]: () => json({ items: docs, next_cursor: null }),
      [`POST /api/v1/agents/${AGENT_ID}/knowledge/uploads`]: (req) => {
        calls.push(req);
        docs = [doc(), ...docs];
        return json(docs[0], 201);
      },
      [`POST /api/v1/agents/${AGENT_ID}/knowledge/faqs`]: (req) => {
        calls.push(req);
        const faq = doc({ id: "f1", kind: "faq", title: "Is there a pool?", filename: null, faq_question: "Is there a pool?", faq_answer: "Yes, on the roof.", status: "ready" });
        docs = [faq, ...docs];
        return json(faq, 201);
      },
    });
    renderApp(`/agents/${AGENT_ID}?tab=knowledge`);
    expect(await screen.findByText("This PDF has no text.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry processing" })).toBeInTheDocument();

    const file = new File(["%PDF-1.4 test"], "Price list.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Choose files to upload"), { target: { files: [file] } });
    expect(await screen.findByText("Price list.pdf")).toBeInTheDocument();
    expect(calls[0]?.path).toContain("/knowledge/uploads");

    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Is there a pool?" } });
    fireEvent.change(screen.getByLabelText("Answer"), { target: { value: "Yes, on the roof." } });
    fireEvent.click(screen.getByRole("button", { name: "Add FAQ" }));
    expect(await screen.findByText("Yes, on the roof.")).toBeInTheDocument();
    expect(calls[1]?.body).toEqual({ question: "Is there a pool?", answer: "Yes, on the roof." });
  });

  it("rejects oversized files before uploading", async () => {
    const fetchMock = mockApi({ ...base, [`GET /api/v1/agents/${AGENT_ID}`]: () => json(makeAgent()) });
    renderApp(`/agents/${AGENT_ID}?tab=knowledge`);
    const big = new File(["x"], "huge.pdf", { type: "application/pdf" });
    Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
    fireEvent.change(await screen.findByLabelText("Choose files to upload"), { target: { files: [big] } });
    expect(await screen.findByText(/huge.pdf: larger than 10 MB/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/uploads"))).toBe(false);
  });
});
