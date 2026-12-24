import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { json, makeMe, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 10_000 };

describe("an invited teammate", () => {
  it("finds the invited email already filled in", async () => {
    mockApi(
      { "POST /api/v1/invitations/preview": () => json({ organization_name: "Greenleaf Homes", status: "pending", role: "agent", email: "asha@example.com" }) },
      { signedOut: true },
    );
    renderApp("/invite#token=abcdefghijkl");
    fireEvent.click(await screen.findByRole("button", { name: /create account/i }, LAZY));
    expect(await screen.findByLabelText("Work email", {}, LAZY)).toHaveValue("asha@example.com");
  });
});

describe("an unconfirmed email on the team page", () => {
  it("can have the confirmation email sent again", async () => {
    const mock = mockApi({ "POST /api/v1/auth/resend-verification": () => json(undefined, 204) }, { me: makeMe("owner", false) });
    renderApp("/settings/team");
    fireEvent.click(await screen.findByRole("button", { name: "Send the email again" }, LAZY));
    expect(await screen.findByText(/^Sent\./)).toBeInTheDocument();
    expect(mock.mock.calls.filter(([u]) => String(u).endsWith("/resend-verification"))).toHaveLength(1);
  });
});

describe("the link that confirms an email", () => {
  it("asks to sign in first and then confirms", async () => {
    const mock = mockApi({}, { signedOut: true });
    renderApp("/verify-email#token=abcdefghijkl");
    expect(await screen.findByText("Sign in to confirm this email", {}, LAZY)).toBeInTheDocument();
    expect(mock.mock.calls.some(([u]) => String(u).endsWith("/verify-email"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByLabelText("Password", {}, LAZY)).toBeInTheDocument();
    expect(sessionStorage.getItem("vkata-verify-token")).toBe("abcdefghijkl");
  });

  it("confirms at once when signed in", async () => {
    mockApi({ "POST /api/v1/auth/verify-email": () => json(undefined, 204) });
    renderApp("/verify-email#token=abcdefghijkl");
    expect(await screen.findByText("Email confirmed", {}, LAZY)).toBeInTheDocument();
  });
});
