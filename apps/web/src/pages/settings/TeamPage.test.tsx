import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Role } from "../../api/auth";
import { json, makeMe, mockApi, ORG_ID, renderApp } from "../../test/app";

const members = (selfRole: Role) => ({
  items: [
    { id: "m1", organization_id: ORG_ID, user_id: "u1", email: "priya@example.com", full_name: "Priya Rao", role: selfRole, joined_at: "2026-11-29T10:00:00Z" },
    { id: "m2", organization_id: ORG_ID, user_id: "u2", email: "ravi@example.com", full_name: "Ravi Kumar", role: "viewer", joined_at: "2026-11-29T11:00:00Z" },
  ],
  next_cursor: null,
});

describe("TeamPage", () => {
  it("lets an admin invite people and change roles", async () => {
    const calls: { method: string; path: string; body: unknown }[] = [];
    mockApi(
      {
        "GET /api/v1/orgs/current/members": () => json(members("admin")),
        "GET /api/v1/orgs/current/invitations": () => json({ items: [], next_cursor: null }),
        "POST /api/v1/orgs/current/invitations": (req) => {
          calls.push(req);
          return json({ id: "i1", email: "new@example.com", role: "manager", status: "pending", expires_at: "2026-12-06T00:00:00Z", created_at: "2026-11-29T00:00:00Z" }, 201);
        },
        "PATCH /api/v1/orgs/current/members/m2": (req) => {
          calls.push(req);
          return json({ ...members("admin").items[1], role: "agent" });
        },
      },
      { me: makeMe("admin") },
    );
    renderApp("/settings/team");

    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "new@example.com" } });
    const roleSelect = screen.getByLabelText("Role");
    // Admins can't grant owner.
    expect(within(roleSelect).queryByRole("option", { name: "owner" })).toBeNull();
    fireEvent.change(roleSelect, { target: { value: "manager" } });
    fireEvent.click(screen.getByRole("button", { name: "Send invite" }));
    expect(await screen.findByText(/Invitation sent to new@example.com/)).toBeInTheDocument();
    expect(calls[0]?.body).toEqual({ email: "new@example.com", role: "manager" });

    fireEvent.change(await screen.findByLabelText("Role for Ravi Kumar"), { target: { value: "agent" } });
    await screen.findByText("Ravi Kumar");
    expect(calls[1]).toMatchObject({ method: "PATCH", body: { role: "agent" } });
    // You can't change your own role.
    expect(screen.queryByLabelText("Role for Priya Rao")).toBeNull();
  });

  it("shows a read-only list to viewers", async () => {
    mockApi({ "GET /api/v1/orgs/current/members": () => json(members("viewer")) }, { me: makeMe("viewer") });
    renderApp("/settings/team");
    expect(await screen.findByText("Ravi Kumar")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send invite" })).toBeNull();
    expect(screen.queryByLabelText("Role for Ravi Kumar")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Pending invitations" })).toBeNull();
  });
});
