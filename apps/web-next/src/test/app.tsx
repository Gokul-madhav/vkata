import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";

import type { Me, Role } from "../api/auth";
import { setAccessToken, setCurrentOrgId } from "../api/client";
import { routes } from "../app/router";
import { ThemeProvider } from "../app/theme";
import { ToastProvider } from "../components/kit/Toast";
import i18n from "../i18n";

export const ORG_ID = "11111111-1111-4111-8111-111111111111";

export function makeMe(role: Role = "owner", verified = true): Me {
  return {
    user: { id: "u1", email: "priya@example.com", full_name: "Priya Rao", email_verified: verified },
    memberships: [
      { organization_id: ORG_ID, organization_name: "Greenleaf Homes", organization_slug: "greenleaf-abc123", role },
    ],
  };
}

export type Handler = (req: { method: string; path: string; body: unknown; headers: Headers }) => Response | Promise<Response>;

export const json = (body: unknown, status = 200) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status });

/** A fake API: handlers keyed by "METHOD /path" (query string ignored). Unknown routes → 404.
 * Defaults: a signed-in session (refresh + me) unless `signedOut`. */
export function mockApi(handlers: Record<string, Handler>, opts: { me?: Me; signedOut?: boolean } = {}) {
  const me = opts.me ?? makeMe();
  const defaults: Record<string, Handler> = opts.signedOut
    ? { "POST /api/v1/auth/refresh": () => json({ error: { code: "session_expired", message: "x" } }, 401) }
    : {
        "POST /api/v1/auth/refresh": () => json({ access_token: "tok", expires_in: 900 }),
        "GET /api/v1/auth/me": () => json(me),
      };
  const all = { ...defaults, ...handlers };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    const method = init?.method ?? "GET";
    const handler = all[`${method} ${url.pathname}`];
    const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    if (!handler) return json({ error: { code: "not_found", message: `no mock for ${method} ${url.pathname}` } }, 404);
    return handler({ method, path: url.pathname, body, headers: new Headers(init?.headers) });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function renderApp(path: string) {
  setAccessToken(null);
  setCurrentOrgId(null);
  try {
    localStorage.clear();
    sessionStorage.clear();
  } catch {
    // ignore
  }
  void i18n.changeLanguage("en");
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const utils = render(
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>,
  );
  return { ...utils, router };
}
