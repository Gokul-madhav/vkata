import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { json, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 10_000 };
const CONTACT = {
  id: "c1", name: "Ravi", phone_e164: "+919800000001", email: null, tags: [], language: "te-IN", timezone: "Asia/Kolkata", source: "manual",
  status: "active", custom_fields: {}, consents: [], created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:00:00Z",
};

describe("contacts", () => {
  it("keeps the keyboard in the consent form, and gives it back to the button", async () => {
    mockApi({
      "GET /api/v1/contacts/c1": () => json(CONTACT),
      "GET /api/v1/contacts/c1/timeline": () => json([]),
    });
    renderApp("/contacts/c1");
    fireEvent.click(await screen.findByRole("button", { name: "Record consent" }, LAZY));
    expect(screen.getByRole("form", { name: "Record consent" })).toContainElement(document.activeElement as HTMLElement);
    fireEvent.click(screen.getAllByRole("button", { name: "Cancel" })[0] as HTMLElement);
    await waitFor(() => expect(screen.getByRole("button", { name: "Record consent" })).toHaveFocus());
  });

  it("says in words that somebody's data was deleted", async () => {
    mockApi({
      "GET /api/v1/contacts/c1": () => json({ ...CONTACT, name: "[erased]", status: "erased", phone_e164: null }),
      "GET /api/v1/contacts/c1/timeline": () => json([]),
    });
    renderApp("/contacts/c1");
    expect((await screen.findAllByText("(deleted at this person's request)", {}, LAZY)).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toContain("[erased]");
  });

  it("takes a contact list that is dropped on the page", async () => {
    let sent = 0;
    mockApi({
      "POST /api/v1/contact-imports": () => {
        sent += 1;
        return json({ error: { code: "bad_file", message: "This file is empty." } }, 422);
      },
    });
    renderApp("/contacts/import");
    const box = await screen.findByText("Drop your contact list here", {}, LAZY);
    fireEvent.drop(box, { dataTransfer: { files: [new File(["phone\n98"], "list.csv")] } });
    expect(await screen.findByText("This file is empty.")).toBeInTheDocument();
    expect(sent).toBe(1);
  });
});
