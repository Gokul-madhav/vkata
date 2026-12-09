import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { apiRequest, setAccessToken } from "../api/client";
import { json, makeMe, mockApi, ORG_ID, renderApp } from "../test/app";
import { safeNext, tokenFromHash } from "./links";

describe("route protection", () => {
  it("sends signed-out visitors to sign in, keeping where they were going", async () => {
    mockApi({}, { signedOut: true });
    const { router } = renderApp("/settings/team");
    expect(
      await screen.findByRole("heading", { name: "Sign in" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
    expect(router.state.location.search).toBe("?next=%2Fsettings%2Fteam");
  });

  it("signs in and lands on the requested page with the org selected", async () => {
    let signedIn = false;
    const api = mockApi(
      {
        "POST /api/v1/auth/refresh": () =>
          signedIn
            ? json({ access_token: "t2", expires_in: 900 })
            : json({ error: { code: "session_expired" } }, 401),
        "POST /api/v1/auth/login": ({ body }) => {
          signedIn = true;
          expect(body).toEqual({
            email: "priya@example.com",
            password: "Correct-horse-9",
          });
          return json({ access_token: "t1", expires_in: 900 });
        },
        "GET /api/v1/auth/me": () => json(makeMe("admin")),
        "GET /api/v1/orgs/current/members": () =>
          json({ items: [], next_cursor: null }),
        "GET /api/v1/orgs/current/invitations": () =>
          json({ items: [], next_cursor: null }),
      },
      { signedOut: true },
    );
    const { router } = renderApp("/login?next=/settings/team");
    fireEvent.change(await screen.findByLabelText("Email"), {
      target: { value: "priya@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "Correct-horse-9" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Team" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/settings/team");
    // Org-scoped calls carry the bearer token and the selected org.
    const membersCall = api.mock.calls.find(([url]) =>
      String(url).includes("/orgs/current/members"),
    );
    const headers = new Headers(membersCall?.[1]?.headers);
    expect(headers.get("Authorization")).toBe("Bearer t1");
    expect(headers.get("X-Org-Id")).toBe(ORG_ID);
  });

  it("shows the login error from the api", async () => {
    mockApi(
      {
        "POST /api/v1/auth/login": () =>
          json(
            {
              error: {
                code: "invalid_credentials",
                message: "Email or password is incorrect",
              },
            },
            401,
          ),
      },
      { signedOut: true },
    );
    renderApp("/login");
    fireEvent.change(await screen.findByLabelText("Email"), {
      target: { value: "a@b.co" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Email or password is incorrect",
    );
  });

  it("sends a user without any organization to onboarding", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json({ ...makeMe(), memberships: [] }),
    });
    renderApp("/");
    expect(
      await screen.findByRole("heading", { name: "Create your organization" }),
    ).toBeInTheDocument();
  });
});

describe("api client", () => {
  it("refreshes once on 401 and retries the request", async () => {
    let calls = 0;
    mockApi({
      "GET /api/v1/orgs/current": ({ headers }) => {
        calls += 1;
        return headers.get("Authorization") === "Bearer fresh"
          ? json({ id: ORG_ID })
          : json(
              {
                error: { code: "invalid_token", message: "Not authenticated" },
              },
              401,
            );
      },
      "POST /api/v1/auth/refresh": () =>
        json({ access_token: "fresh", expires_in: 900 }),
    });
    setAccessToken("stale");
    await expect(apiRequest("GET", "/api/v1/orgs/current")).resolves.toEqual({
      id: ORG_ID,
    });
    expect(calls).toBe(2);
  });

  it("does not loop when the refresh fails", async () => {
    let calls = 0;
    mockApi(
      {
        "GET /api/v1/orgs/current": () => {
          calls += 1;
          return json(
            { error: { code: "invalid_token", message: "Not authenticated" } },
            401,
          );
        },
      },
      { signedOut: true },
    );
    setAccessToken("stale");
    await expect(
      apiRequest("GET", "/api/v1/orgs/current"),
    ).rejects.toMatchObject({ status: 401 });
    expect(calls).toBe(1);
  });
});

describe("links", () => {
  it("only follows same-site redirects", () => {
    expect(safeNext("/settings/team")).toBe("/settings/team");
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext("/\\evil.example")).toBe("/");
    expect(safeNext(null)).toBe("/");
  });

  it("reads tokens from the URL fragment", () => {
    expect(tokenFromHash("#token=abcdefghijkl")).toBe("abcdefghijkl");
    expect(tokenFromHash("#token=short")).toBeNull();
    expect(tokenFromHash("")).toBeNull();
  });
});

describe("verify banner", () => {
  it("appears for unverified users and resends the email", async () => {
    const api = mockApi(
      {
        "POST /api/v1/auth/resend-verification": () =>
          new Response(null, { status: 204 }),
      },
      {
        me: makeMe("owner", false),
      },
    );
    renderApp("/");
    fireEvent.click(
      await screen.findByRole("button", { name: "Resend email" }),
    );
    await waitFor(() =>
      expect(screen.getByText("Sent. Check your inbox.")).toBeInTheDocument(),
    );
    expect(
      api.mock.calls.some(([url]) =>
        String(url).endsWith("/auth/resend-verification"),
      ),
    ).toBe(true);
  });
});
