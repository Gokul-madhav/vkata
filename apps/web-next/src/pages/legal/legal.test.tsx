import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 4000 };
vi.stubGlobal("scrollTo", vi.fn());

describe("public policy pages", () => {
  it.each([
    ["/about", "About us"],
    ["/contact", "Contact us"],
    ["/pricing", "Pricing"],
    ["/terms", "Terms and conditions"],
    ["/privacy", "Privacy policy"],
    ["/refunds", "Cancellation and refund policy"],
    ["/delivery", "Shipping and delivery policy"],
  ])("%s opens without signing in", async (path, title) => {
    mockApi({}, { signedOut: true });
    renderApp(path);
    expect(await screen.findByRole("heading", { level: 1, name: title }, LAZY)).toBeInTheDocument();
    // No raw markup left in the text.
    expect(document.body.textContent).not.toMatch(/\[\[|\{\w+\}/);
  });

  it("the landing page footer links to every policy", async () => {
    mockApi({}, { signedOut: true });
    renderApp("/welcome");
    const nav = await screen.findByRole("navigation", { name: "Company and policies" }, LAZY);
    const hrefs = within(nav).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["/about", "/contact", "/pricing", "/terms", "/privacy", "/refunds", "/delivery"]);
  });
});
