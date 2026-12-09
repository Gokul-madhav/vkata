import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Contact, ContactImport, ContactSummary, ImportPreview, UploadedImport } from "../../api/contacts";
import { json, makeMe, mockApi, renderApp } from "../../test/app";
import { fieldKey, splitTags } from "./tags";

const CONTACT_ID = "44444444-4444-4444-8444-444444444444";
const IMPORT_ID = "55555555-5555-4555-8555-555555555555";

const summary: ContactSummary = {
  id: CONTACT_ID,
  phone_e164: "+919876543210",
  name: "Ravi Kumar",
  status: "active",
  tags: ["site-visit"],
  language: "en-IN",
  suppressed: false,
  consent_purposes: ["service"],
  created_at: "2026-11-29T09:00:00Z",
};

const contact: Contact = {
  ...summary,
  email: null,
  timezone: "Asia/Kolkata",
  custom_fields: { budget: "80L" },
  source: "manual",
  updated_at: "2026-11-29T09:00:00Z",
  consents: [
    {
      id: "c1",
      purpose: "service",
      source: "web_form",
      captured_at: "2026-11-29T09:00:00Z",
      expires_at: "2026-12-06T09:00:00Z",
      evidence_ref: "form #12",
      dlt_registered: false,
      dlt_consent_ref: null,
      revoked_at: null,
      revoked_reason: null,
      created_at: "2026-11-29T09:00:00Z",
      valid: true,
    },
  ],
};

describe("contact helpers", () => {
  it("splits tags on commas, semicolons and pipes", () => {
    expect(splitTags(" hot lead, VIP;x | ,")).toEqual(["hot lead", "VIP", "x"]);
  });
  it("turns column names into custom field keys", () => {
    expect(fieldKey("Site Visit Date")).toBe("site_visit_date");
    expect(fieldKey("2nd phone")).toBe("f_2nd_phone");
  });
});

describe("contacts list", () => {
  it("shows contacts with consent and status, and filters by consent", async () => {
    const queries: string[] = [];
    const fetchMock = mockApi({
      "GET /api/v1/contacts": () => json({ items: [summary], next_cursor: null }),
      "GET /api/v1/contacts/tags": () => json([{ tag: "site-visit", count: 1 }]),
    });
    renderApp("/contacts");
    expect(await screen.findByRole("link", { name: "Ravi Kumar" })).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("Service")).toBeInTheDocument();
    expect(within(table).getByText("Active")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Consent"), { target: { value: "promotional" } });
    await waitFor(() => {
      for (const [input] of fetchMock.mock.calls) queries.push(String(input));
      expect(queries.some((u) => u.includes("consent=promotional"))).toBe(true);
    });
  });

  it("hides add and import for viewers", async () => {
    mockApi(
      {
        "GET /api/v1/contacts": () => json({ items: [], next_cursor: null }),
        "GET /api/v1/contacts/tags": () => json([]),
      },
      { me: makeMe("viewer") },
    );
    renderApp("/contacts");
    expect(await screen.findByText("No contacts found")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add contact" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Import CSV / Excel" })).not.toBeInTheDocument();
  });

  it("shows the server's reason when a number is invalid", async () => {
    mockApi({
      "GET /api/v1/contacts": () => json({ items: [], next_cursor: null }),
      "GET /api/v1/contacts/tags": () => json([]),
      "POST /api/v1/contacts": () =>
        json(
          { error: { code: "validation_error", message: "x", details: [{ loc: ["body", "phone"], msg: "Not a valid Indian number" }] } },
          422,
        ),
    });
    renderApp("/contacts");
    fireEvent.click(await screen.findByRole("button", { name: "Add contact" }));
    const form = screen.getByRole("form", { name: "Add a contact" });
    fireEvent.change(within(form).getByLabelText("Phone number"), { target: { value: "12345" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add contact" }));
    expect(await screen.findByText("phone: Not a valid Indian number")).toBeInTheDocument();
  });
});

describe("contact detail", () => {
  it("shows consents and records a new one", async () => {
    let sent: unknown = null;
    mockApi({
      [`GET /api/v1/contacts/${CONTACT_ID}`]: () => json(contact),
      [`GET /api/v1/contacts/${CONTACT_ID}/timeline`]: () =>
        json([{ at: "2026-11-29T09:00:00Z", kind: "audit", title: "Contact created", detail: {} }]),
      [`POST /api/v1/contacts/${CONTACT_ID}/consents`]: ({ body }) => {
        sent = body;
        return json({ ...contact.consents[0], id: "c2", purpose: "promotional" }, 201);
      },
    });
    renderApp(`/contacts/${CONTACT_ID}`);
    expect(await screen.findByRole("heading", { name: "Ravi Kumar" })).toBeInTheDocument();
    expect(screen.getByText(/evidence: form #12/)).toBeInTheDocument();
    expect(await screen.findByText("Contact created")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Record consent" }));
    const form = screen.getByRole("form", { name: "Record consent" });
    fireEvent.change(within(form).getByLabelText("Purpose"), { target: { value: "promotional" } });
    fireEvent.change(within(form).getByLabelText("Evidence"), { target: { value: "IVR log 77" } });
    fireEvent.click(within(form).getByRole("checkbox"));
    fireEvent.click(within(form).getByRole("button", { name: "Save consent" }));
    await waitFor(() =>
      expect(sent).toMatchObject({ purpose: "promotional", evidence_ref: "IVR log 77", dlt_registered: true }),
    );
  });

  it("asks before opting out, then reports what changed", async () => {
    mockApi({
      [`GET /api/v1/contacts/${CONTACT_ID}`]: () => json(contact),
      [`GET /api/v1/contacts/${CONTACT_ID}/timeline`]: () => json([]),
      [`POST /api/v1/contacts/${CONTACT_ID}/opt-out`]: () =>
        json({ suppressed: true, consents_revoked: 1, calls_cancelled: 2 }),
    });
    renderApp(`/contacts/${CONTACT_ID}`);
    fireEvent.click(await screen.findByRole("button", { name: "Opt out" }));
    expect(screen.getByText(/goes on the suppression list/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Yes, opt out" }));
    expect(await screen.findByText(/1 consent\(s\) revoked, 2 queued call\(s\) cancelled/)).toBeInTheDocument();
  });

  it("only admins see erase", async () => {
    mockApi(
      {
        [`GET /api/v1/contacts/${CONTACT_ID}`]: () => json(contact),
        [`GET /api/v1/contacts/${CONTACT_ID}/timeline`]: () => json([]),
      },
      { me: makeMe("manager") },
    );
    renderApp(`/contacts/${CONTACT_ID}`);
    expect(await screen.findByRole("button", { name: "Delete" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Erase personal data" })).not.toBeInTheDocument();
  });
});

describe("import wizard", () => {
  const base: ContactImport = {
    id: IMPORT_ID,
    filename: "leads.csv",
    file_format: "csv",
    size_bytes: 100,
    status: "uploaded",
    columns: ["Mobile", "Full name", "Budget"],
    rows_total: 3,
    rows_created: 0,
    rows_updated: 0,
    rows_skipped: 0,
    rows_failed: 0,
    has_error_report: false,
    error: null,
    created_at: "2026-11-29T09:00:00Z",
    completed_at: null,
  };
  const uploaded: UploadedImport = {
    ...base,
    suggested_mapping: { fields: { phone: "Mobile", name: "Full name" }, custom_fields: {} },
    sample: [["9876543210", "Ravi", "80L"]],
  };
  const preview: ImportPreview = {
    counts: { total: 3, create: 2, update: 0, skip: 0, error: 1 },
    rows: [{ row: 4, action: "error", phone: null, name: "", tags: [], errors: ["Not a valid Indian number"] }],
  };

  it("uploads, maps, previews and confirms with consent", async () => {
    let confirmed: unknown = null;
    mockApi({
      "POST /api/v1/contact-imports": () => json(uploaded, 201),
      [`POST /api/v1/contact-imports/${IMPORT_ID}/preview`]: () => json(preview),
      [`POST /api/v1/contact-imports/${IMPORT_ID}/confirm`]: ({ body }) => {
        confirmed = body;
        return json({ ...base, status: "importing" }, 202);
      },
      [`GET /api/v1/contact-imports/${IMPORT_ID}`]: () =>
        json({ ...base, status: "completed", rows_created: 2, rows_failed: 1, has_error_report: true }),
    });
    renderApp("/contacts/import");
    const file = new File(["Mobile,Full name\n"], "leads.csv", { type: "text/csv" });
    fireEvent.change(await screen.findByLabelText("Contact file"), { target: { files: [file] } });

    // Step 2: the server's suggestion is pre-selected; the extra column becomes a custom field.
    expect(await screen.findByLabelText("Phone number (required)")).toHaveValue("Mobile");
    expect(screen.getByText("(budget)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Check rows" }));

    // Step 3: counts and the problem rows.
    expect(await screen.findByText("Not a valid Indian number")).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: "Import 2 contacts" });
    fireEvent.click(screen.getByLabelText(/Every person in this file gave consent/));
    expect(confirm).toBeDisabled(); // evidence required
    fireEvent.change(screen.getByLabelText("Evidence"), { target: { value: "Website enquiries Nov" } });
    fireEvent.click(confirm);

    expect(await screen.findByText(/2 new, 0 updated, 0 skipped, 1 with errors/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download error report" })).toBeInTheDocument();
    expect(confirmed).toMatchObject({
      mapping: { fields: { phone: "Mobile", name: "Full name" }, custom_fields: { budget: "Budget" } },
      on_duplicate: "skip",
      consent: { purpose: "service", evidence_ref: "Website enquiries Nov" },
    });
  });
});
