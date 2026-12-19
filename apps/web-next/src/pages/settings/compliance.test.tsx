import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";

import type { ComplianceProfile, ComplianceReference, PhoneNumber } from "../../api/compliance";
import { numberProblems, stepsLeft } from "../../lib/readiness";
import { json, makeMe, mockApi, renderApp } from "../../test/app";

const LAZY = { timeout: 4000 };
const EMPTY: ComplianceProfile = {
  kyc_status: "not_started", kyc_document_type: null, kyc_reference: null, a2p_declaration_status: "not_declared", a2p_declared_at: null,
  a2p_declaration_ref: null, dlt_pe_id: null, dlt_tm_id: null, is_bfsi: false, bfsi_regulator: null, calling_window_start: "10:00:00",
  calling_window_end: "18:00:00", updated_at: null,
};
const DONE: ComplianceProfile = { ...EMPTY, kyc_status: "approved", a2p_declaration_status: "confirmed", a2p_declared_at: "2026-12-01", dlt_pe_id: "PE1" };
const num = (over: Partial<PhoneNumber>): PhoneNumber => ({
  id: "n1", e164: "+911601234567", label: "Sales line", provider: "plivo", series: "1601", allowed_categories: ["service"],
  dlt_header_status: "approved", a2p_declared: true, status: "active", created_at: "", ...over,
});
const REF: ComplianceReference = {
  content_categories: [], series: {}, reasons: {}, platform_window: { start: "09:00", end: "21:00" },
  consent_validity: { promotional_days: 180, service_days: 365, transactional_minutes: 10 }, allow_landline_commercial: true,
  require_dlt_consent_registration: false, dnd_mode: "off", platform_review: true,
};

function open(profile: ComplianceProfile, numbers: PhoneNumber[], role: "owner" | "viewer" = "owner") {
  const sent: unknown[] = [];
  mockApi(
    {
      "GET /api/v1/compliance/profile": () => json(profile),
      "PUT /api/v1/compliance/profile": ({ body }) => {
        sent.push(body);
        return json({ ...profile, ...(body as object) });
      },
      "GET /api/v1/compliance/reference": () => json(REF),
      "GET /api/v1/phone-numbers": () => json(numbers),
      "PATCH /api/v1/phone-numbers/n1": ({ body }) => {
        sent.push(body);
        return json({ ...numbers[0], ...(body as object) });
      },
      "GET /api/v1/suppressions": () => json({ items: [], next_cursor: null }),
    },
    { me: makeMe(role) },
  );
  renderApp("/settings/compliance");
  return sent;
}

describe("compliance page", () => {
  // jsdom has no scrollIntoView (the dropdown uses it).
  beforeAll(() => {
    Element.prototype.scrollIntoView = () => undefined;
  });

  it("says what is left and shows no form until a line is opened", async () => {
    open(EMPTY, []);
    expect(await screen.findByText("3 things left before you can call", {}, LAZY)).toBeInTheDocument();
    const main = within(screen.getByRole("main"));
    expect(main.queryAllByRole("textbox")).toHaveLength(0);
    expect(main.getByText("10:00 to 18:00")).toBeInTheDocument();
    expect(main.getByText("Only 09:00 to 21:00")).toBeInTheDocument();
  });

  it("sends documents for checking and leaves the rest of the profile alone", async () => {
    const sent = open({ ...EMPTY, dlt_pe_id: "PE9" }, []);
    fireEvent.click(await screen.findByRole("button", { name: /Business documents/ }, LAZY));
    const form = within(screen.getByRole("form", { name: "Business documents" }));
    expect(form.getByRole("button", { name: "Send for checking" })).toBeDisabled();
    fireEvent.click(form.getByLabelText("Which document"));
    fireEvent.click(screen.getByRole("option", { name: "GST certificate", hidden: true }));
    fireEvent.change(form.getByLabelText("Document number"), { target: { value: " 36ABCDE " } });
    fireEvent.click(form.getByRole("button", { name: "Send for checking" }));
    expect(await screen.findByText("Being checked")).toBeInTheDocument();
    expect(sent).toEqual([
      expect.objectContaining({ kyc_status: "submitted", kyc_document_type: "gst", kyc_reference: "36ABCDE", dlt_pe_id: "PE9", calling_window_start: "10:00", calling_window_end: "18:00" }),
    ]);
    expect(screen.queryByRole("form")).not.toBeInTheDocument();
  });

  it("is ready once everything is in place, and a number can be switched off", async () => {
    const sent = open(DONE, [num({})]);
    expect(await screen.findByText("You're ready to call", {}, LAZY)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /\+911601234567/ }));
    fireEvent.click(screen.getByLabelText("Use this number for calls"));
    await waitFor(() => expect(sent).toEqual([{ status: "inactive" }]));
  });

  it("is read-only for a viewer", async () => {
    open(DONE, [num({ a2p_declared: false })], "viewer");
    expect(await screen.findByText("Not ready", {}, LAZY)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Business documents|Add number|\+9116/ })).not.toBeInTheDocument();
  });

  it("works out readiness the way the api's gate does", () => {
    const landline = num({ series: "landline", dlt_header_status: "not_required" });
    expect(stepsLeft(DONE, [num({})], REF)).toEqual([]);
    expect(stepsLeft({ ...DONE, dlt_pe_id: null }, [num({})], REF)).toEqual(["dlt"]);
    expect(stepsLeft({ ...DONE, dlt_pe_id: null }, [num({}), landline], REF)).toEqual([]); // the landline can call
    expect(stepsLeft({ ...DONE, dlt_pe_id: null }, [num({ dlt_header_status: "pending" })], REF)).toEqual(["dlt", "number"]);
    expect(stepsLeft({ ...EMPTY, kyc_status: "submitted" }, [], REF)).toEqual(["kyc", "a2p", "number"]);
    expect(numberProblems(num({ series: "1600" }), DONE, REF)).toEqual(["bfsi"]);
    expect(numberProblems(landline, DONE, { ...REF, allow_landline_commercial: false })).toEqual(["landline"]);
    expect(numberProblems(num({ status: "inactive", a2p_declared: false, dlt_header_status: "rejected" }), DONE, REF)).toEqual(["off", "undeclared", "headerRejected"]);
  });
});
