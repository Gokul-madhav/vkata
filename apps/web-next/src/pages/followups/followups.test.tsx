import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";

import { json, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 8000 };
const ITEM = {
  id: "f1", kind: "callback", status: "open", priority: "normal", details: "Asked to be called: tomorrow evening\nWants the price of a 3BHK with parking",
  requested_time: null, notes: "", source: "voice_agent", due_at: null, assigned_to: null, assignee_name: null, call_id: "k1", contact_id: "c1",
  contact_name: "Suresh", to_masked: "+91******2338", phone: "+919848022338", campaign_id: null, campaign_name: null,
  callback_at: null, callback_call_id: null, callback_status: null, created_at: "2026-12-24T05:00:00Z",
};
const CONTACT = {
  id: "c1", name: "Suresh", phone_e164: "+919848022338", email: null, language: "te-IN", timezone: "Asia/Kolkata", source: "manual", status: "active",
  suppressed: false, custom_fields: {}, tags: [], consents: [], created_at: "2026-12-24T05:00:00Z", updated_at: "2026-12-24T05:00:00Z",
};

describe("follow-ups", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = () => undefined; // the dropdown uses it
  });

  it("shows the number to tap and all of what the customer asked for", async () => {
    mockApi({ "GET /api/v1/followups": () => json({ items: [ITEM, { ...ITEM, id: "f2", contact_name: null, phone: null }], total: 2, page: 1, page_size: 50 }) });
    renderApp("/followups");
    expect(await screen.findByRole("link", { name: "Call +919848022338" }, LAZY)).toHaveAttribute("href", "tel:+919848022338");
    expect(screen.getAllByText(/Wants the price of a 3BHK with parking/)).toHaveLength(2);
    expect(screen.getByText("+91******2338")).toBeInTheDocument(); // someone who may not call sees it masked
  });

  it("adds a follow-up by hand from a contact", async () => {
    let sent: unknown;
    mockApi({
      "GET /api/v1/contacts/c1": () => json(CONTACT),
      "GET /api/v1/contacts/c1/timeline": () => json([]),
      "POST /api/v1/followups": ({ body }) => {
        sent = body;
        return json(ITEM, 201);
      },
    });
    renderApp("/contacts/c1");
    expect(await screen.findByRole("link", { name: "Call +919848022338" }, LAZY)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add a follow-up" }));
    const dialog = within(screen.getByRole("dialog", { name: "Add a follow-up" }));
    fireEvent.change(dialog.getByLabelText("Details (optional)"), { target: { value: "Send the brochure" } });
    fireEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent).toEqual({ contact_id: "c1", kind: "callback", details: "Send the brochure", due_at: null }));
    expect(await screen.findByText("Added to Follow-ups")).toBeInTheDocument();
  });
});
