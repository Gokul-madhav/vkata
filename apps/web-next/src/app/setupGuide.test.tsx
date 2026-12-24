import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { json, mockApi, renderApp } from "../test/app";

const page = (items: unknown[]) => () => json({ items, total: items.length, page: 1, page_size: 25 });
const AGENT = { id: "a1", name: "Asha", description: "", languages: ["te-IN"], status: "draft", has_unpublished_changes: true, current_version_no: null, created_at: "", updated_at: "" };

function open(path: string, more: Parameters<typeof mockApi>[0] = {}) {
  mockApi({
    "GET /api/v1/agents": page([AGENT]),
    "GET /api/v1/calls": page([]),
    "GET /api/v1/campaigns": page([]),
    "GET /api/v1/contacts": page([]),
    "GET /api/v1/phone-numbers": () => json([]),
    ...more,
  });
  return renderApp(path);
}

/** matchMedia of a phone. */
const onPhone = () =>
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("767px"), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
afterEach(() => vi.unstubAllGlobals());

describe("floating setup guide", () => {
  it("offers the next step as a wide bar on ordinary pages", async () => {
    open("/campaigns");
    expect(await screen.findByRole("button", { name: "Do it" }, { timeout: 10_000 })).toBeInTheDocument();
  });

  it("is only a small round button on an agent's page, off its Save and Delete buttons", async () => {
    open("/agents/a1");
    const round = await screen.findByRole("button", { name: /^Setup guide/ }, { timeout: 10_000 });
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
    fireEvent.click(round);
    expect(await screen.findByRole("button", { name: "Collapse" })).toBeInTheDocument();
  });

  it("is small on pages with forms, and gives way as soon as somebody works on the page", async () => {
    const { router } = open("/settings/org");
    const round = await screen.findByRole("button", { name: /^Setup guide/ }, { timeout: 10_000 });
    expect(screen.queryByRole("button", { name: "Do it" })).not.toBeInTheDocument();
    fireEvent.click(round);
    expect(screen.getByRole("button", { name: "Collapse" })).toBeInTheDocument();
    fireEvent.focusIn(document.querySelector("main") as HTMLElement);
    expect(screen.queryByRole("button", { name: "Collapse" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Setup guide/ }));
    await act(() => router.navigate("/campaigns"));
    expect(await screen.findByRole("button", { name: "Do it" }, { timeout: 10_000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Collapse" })).not.toBeInTheDocument();
  });

  it("sits in the page header on a phone, together with the chat", async () => {
    onPhone();
    open("/campaigns");
    const round = await screen.findByRole("button", { name: /^Setup guide/ }, { timeout: 10_000 });
    expect(round.closest("header")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Open the assistant" }).closest("header")).not.toBeNull();
  });

  it("tells about the calling number at the start, until there is one", async () => {
    open("/campaigns");
    fireEvent.click(await screen.findByRole("button", { name: /^Setup guide/ }, { timeout: 10_000 }));
    expect(await screen.findByText(/mobile number/)).toBeInTheDocument();
    const steps = screen.getAllByRole("listitem").map((li) => li.textContent ?? "");
    const at = (word: RegExp) => steps.findIndex((s) => word.test(s));
    expect(at(/number/i)).toBeGreaterThan(-1);
  });

  it("stays away when a list could not be read", async () => {
    open("/campaigns", { "GET /api/v1/contacts": () => json({ error: { code: "x", message: "x" } }, 500) });
    expect(await screen.findByRole("heading", { name: "Campaigns" }, { timeout: 10_000 })).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 300));
    expect(screen.queryByRole("button", { name: /^Setup guide/ })).not.toBeInTheDocument();
  });
});
