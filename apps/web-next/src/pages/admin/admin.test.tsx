import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { json, makeMe, mockApi, renderApp } from "../../test/app";

const ORG = {
  id: "o1", name: "Sri Clinic", created_at: "2026-12-01T00:00:00Z", owner_email: "asha@example.com", members: 1, plan_code: "free", plan_name: "Free",
  minutes_used: 0, minutes_included: 0, credits_left: 5, kyc_status: "submitted", numbers: 0, numbers_waiting: 0, calls_month: 0, inbound_until: null, max_agents: null,
};
const DETAIL = {
  org: ORG, numbers: [], refunds: [],
  profile: {
    kyc_status: "submitted", kyc_document_type: "gst", kyc_reference: "36ABCDE1234F1Z5", kyc_reject_reason: null, a2p_declaration_status: "not_declared",
    a2p_declared_at: null, a2p_declaration_ref: null, dlt_pe_id: null, dlt_tm_id: null, is_bfsi: false, bfsi_regulator: null, calling_window_start: null, calling_window_end: null,
  },
};

it("asks the platform admin why before it rejects documents", async () => {
  let sent: unknown;
  mockApi(
    {
      "GET /api/v1/admin/orgs": () => json([ORG]),
      "GET /api/v1/admin/orgs/o1": () => json(DETAIL),
      "GET /api/v1/admin/plans": () => json([]),
      "PATCH /api/v1/admin/orgs/o1/compliance": ({ body }) => {
        sent = body;
        return json(DETAIL.profile);
      },
    },
    { me: { ...makeMe(), platform_admin: true } },
  );
  renderApp("/admin");
  fireEvent.click(await screen.findByRole("button", { name: "Sri Clinic" }, { timeout: 10_000 }));
  fireEvent.click(await screen.findByRole("button", { name: "Reject KYC" }));
  const box = within(screen.getByRole("dialog", { name: "Reject the documents" }));
  expect(box.getByRole("button", { name: "Reject" })).toBeDisabled();
  fireEvent.change(box.getByLabelText(/Why\?/), { target: { value: "The GST number has a wrong digit." } });
  fireEvent.click(box.getByRole("button", { name: "Reject" }));
  await waitFor(() => expect(sent).toEqual({ kyc_status: "rejected", reason: "The GST number has a wrong digit." }));
});
