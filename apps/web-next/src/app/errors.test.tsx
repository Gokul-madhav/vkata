import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, errorLines } from "../api/client";
import { ErrorState } from "../components/kit";
import "../i18n";
import { loadPage, PageLoadError } from "../lib/loadPage";
import { RouteErrorPage } from "../pages/RouteErrorPage";
import { json, mockApi, renderApp } from "../test/app";

const STALE = new TypeError("Failed to fetch dynamically imported module: http://x/assets/AgentPage-old.js");
const stale = () => Promise.reject(STALE);

function renderFailing(error: unknown) {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const Boom = () => {
    throw error;
  };
  render(<RouterProvider router={createMemoryRouter([{ path: "/", element: <Boom />, errorElement: <RouteErrorPage /> }])} />);
}

describe("loading a page's code", () => {
  beforeEach(() => sessionStorage.clear());

  it("reloads once after an update, then gives up instead of looping", async () => {
    const env = { serverUp: () => Promise.resolve(true), reload: vi.fn() };
    void loadPage(stale, env);
    await vi.waitFor(() => expect(env.reload).toHaveBeenCalledTimes(1));
    await expect(loadPage(stale, env)).rejects.toBeInstanceOf(PageLoadError);
    expect(env.reload).toHaveBeenCalledTimes(1);
  });

  it("can reload again for a later update, once a page has loaded", async () => {
    const env = { serverUp: () => Promise.resolve(true), reload: vi.fn() };
    void loadPage(stale, env);
    await vi.waitFor(() => expect(env.reload).toHaveBeenCalledTimes(1));
    await loadPage(() => Promise.resolve("ok"), env);
    void loadPage(stale, env);
    await vi.waitFor(() => expect(env.reload).toHaveBeenCalledTimes(2));
  });

  it("does not reload while the server is down", async () => {
    const env = { serverUp: () => Promise.resolve(false), reload: vi.fn() };
    await expect(loadPage(stale, env)).rejects.toBeInstanceOf(PageLoadError);
    expect(env.reload).not.toHaveBeenCalled();
  });
});

describe("error pages", () => {
  it("shows plain words, never the raw error, when a page fails to load or crashes", () => {
    renderFailing(new PageLoadError(STALE));
    expect(screen.getByRole("heading", { name: "This page did not load" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/dynamically imported|Hey developer/);
  });

  it("shows the 500 page when a screen crashes", () => {
    renderFailing(new TypeError("x is undefined"));
    expect(screen.getByText("500")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("undefined");
  });

  it("shows a 404 page inside the app for an unknown address and a deleted agent", async () => {
    mockApi({});
    const first = renderApp("/no/such/page");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
    first.unmount();

    mockApi({ "GET /api/v1/agents/catalog": () => json({}) });
    renderApp("/agents/gone");
    expect(await screen.findByRole("heading", { name: "Page not found" }, { timeout: 10_000 })).toBeInTheDocument();
  });

  it.each([
    ["the connection drops", () => Promise.reject(new TypeError("Failed to fetch")), "Can't connect to Vakta"],
    ["the server restarts", () => json(null, 502), "Something went wrong"],
  ])("does not ask to sign in again when %s", async (_why, refresh, title) => {
    mockApi({ "POST /api/v1/auth/refresh": refresh });
    const { router } = renderApp("/calls");
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/calls");
  });

  it("shows the plan limit and a link to billing on a 402", () => {
    const error = new ApiError(402, "plan_limit_agents", "Your plan allows 2 agents.", "r1");
    render(<RouterProvider router={createMemoryRouter([{ path: "/", element: <ErrorState page error={error} /> }])} />);
    expect(screen.getByText("402")).toBeInTheDocument();
    expect(screen.getByText("Your plan allows 2 agents.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans and credits" })).toHaveAttribute("href", "/billing");
  });

  it("turns technical errors into plain words and keeps useful api messages", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(errorLines(STALE)[0]).toMatch(/went wrong on our side/);
    expect(errorLines(new ApiError(0, "network_error", "Cannot reach the API", null))[0]).toMatch(/internet connection/);
    expect(errorLines(new ApiError(502, "http_error", "Request failed (502)", null))[0]).toMatch(/went wrong on our side/);
    expect(errorLines(new ApiError(409, "conflict", "Already published", null))).toEqual(["Already published"]);
  });

  it("never shows a raw field name for a mistake in a form", () => {
    const invalid = (loc: unknown[], msg: string, type: string) => new ApiError(422, "validation_error", "Request is invalid", null, [{ loc, msg, type }]);
    expect(errorLines(invalid(["body", "phone"], "Not a valid Indian phone number", "value_error"))).toEqual(["Not a valid Indian phone number"]);
    const short = invalid(["body", "phone"], "String should have at least 6 characters", "string_too_short");
    expect(errorLines(short)).toEqual(["Phone: must have at least 6 characters"]);
    expect(errorLines(invalid(["body", "hours", 2, "slot_minutes"], "Field required", "missing"))).toEqual(["Slot minutes: Field required"]);
  });
});
