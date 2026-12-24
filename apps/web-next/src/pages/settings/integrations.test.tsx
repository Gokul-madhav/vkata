import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";

import type { IntegrationState, WhatsAppState } from "../../api/integrations";
import { json, mockApi, renderApp } from "../../test/app";
import { GUIDES, KEY_FIELDS } from "./connectGuides";

const LAZY = { timeout: 10_000 };
const app = (kind: string, title: string, over: Partial<IntegrationState> = {}): IntegrationState => ({
  id: over.status ? `id-${kind}` : null, kind, title, description: `About ${title}`, status: "disconnected", account_email: null,
  spreadsheet_url: null, include_phone: false, events: [], last_error: null, last_delivery_at: null, connected_at: null, whatsapp: null, ...over,
});
const off = { enabled: false, template: "", language: "", params: [] };
const WA: WhatsAppState = {
  messages: { details: off, appointment: off, missed: off, team: off }, team_number: "", opt_in_confirmed: false,
  phone_number: "+91 90000 11111", verified_name: "Greenleaf",
  fields: { details: ["customer_name", "request"], appointment: ["when"], missed: ["customer_name", "business_name"], team: ["summary"] },
};

function open(apps: IntegrationState[], deliveries: unknown[] = []) {
  const sent: { path: string; body: unknown }[] = [];
  const keep = ({ path, body }: { path: string; body: unknown }) => {
    sent.push({ path, body });
    return json(apps[0]);
  };
  mockApi({
    "GET /api/v1/integrations": () => json(apps),
    "GET /api/v1/webhooks/endpoints": () => json([]),
    "GET /api/v1/webhooks/deliveries": () => json({ items: deliveries, total: deliveries.length, page: 1, page_size: 25 }),
    "GET /api/v1/integrations/whatsapp/templates": () => json([{ name: "missed_call", language: "en", text: "Hi {{1}}. {{2}}", blanks: 2 }]),
    "PUT /api/v1/integrations/whatsapp/messages": keep,
    "POST /api/v1/integrations/slack/connect": keep,
    "POST /api/v1/integrations/google-calendar/connect": (req) => {
      keep(req);
      return json({ authorize_url: "#google" });
    },
  });
  renderApp("/integrations");
  return sent;
}

describe("integrations page", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = () => undefined;
  });

  it("connects Slack with a pasted link", async () => {
    const sent = open([app("slack", "Slack"), app("hubspot", "HubSpot")]);
    fireEvent.click(await screen.findByRole("button", { name: "Connect Slack" }, LAZY));
    fireEvent.click(screen.getByRole("button", { name: "All apps" }));
    expect(screen.getByRole("button", { name: "Connect Slack" })).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Connect Slack" }));
    const form = screen.getByLabelText("Webhook URL");
    expect(form).toHaveAttribute("type", "password");
    expect(screen.getByRole("heading", { name: "Create a Slack app" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show me where to find the Webhook URL" }));
    expect(screen.getByRole("heading", { name: "Copy the webhook URL" })).toBeInTheDocument();
    expect(screen.getByText("Step 4 of 4")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect" })).toBeDisabled();
    fireEvent.change(form, { target: { value: " https://hooks.slack.com/services/T/B/x " } });
    fireEvent.click(screen.getByRole("button", { name: "Connect" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.body).toEqual({ webhook_url: "https://hooks.slack.com/services/T/B/x" });
  });

  it("asks each business for its own Google keys", async () => {
    const at = "http://localhost:8000/api/v1/integrations/google-sheets/callback";
    const sent = open([app("google_calendar", "Google Calendar", { redirect_url: at, has_client: false })]);
    fireEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }, LAZY));
    expect(screen.queryByRole("button", { name: "Connect with my saved keys" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getAllByText(at)).not.toHaveLength(0);
    fireEvent.change(screen.getByLabelText("Client ID"), { target: { value: "1-a.apps.googleusercontent.com" } });
    fireEvent.change(screen.getByLabelText("Client secret"), { target: { value: "shh" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue to Google" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.body).toEqual({ client_id: "1-a.apps.googleusercontent.com", client_secret: "shh" });
  });

  it("offers the Google keys the business saved before", async () => {
    const sent = open([app("google_calendar", "Google Calendar", { has_client: true })]);
    fireEvent.click(await screen.findByRole("button", { name: "Connect Google Calendar" }, LAZY));
    fireEvent.click(screen.getByRole("button", { name: "Connect with my saved keys" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.body).toEqual({});
  });

  it("groups apps, and shows an app's own activity with the reason something was left out", async () => {
    const left = {
      id: "d1", event_id: "e", event_type: "call.missed", target: "WhatsApp", endpoint_id: null, integration_id: "id-slack", status: "succeeded", attempts: 1,
      next_attempt_at: null, last_status_code: null, last_error: "Not sent: the number is on the do-not-call list.", response_ms: null, delivered_at: null,
      replay_of: null, created_at: "2026-12-20T06:00:00Z", call_id: null, followup_id: null,
    };
    open([app("slack", "Slack", { status: "connected", connected_at: "x", events: ["call.missed"] }), app("hubspot", "HubSpot")], [left]);
    expect(await screen.findByRole("heading", { name: "Your connected apps" }, LAZY)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect HubSpot" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Manage Slack" }));
    expect(await screen.findByText(/do-not-call list/)).toBeInTheDocument();
    expect(screen.getByText("Left out")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "All apps" }));
    expect(screen.getByRole("tab", { name: "Webhooks" })).toBeInTheDocument();
  });

  it("every box has a guide step that says where to find it", () => {
    for (const [kind, fields] of Object.entries(KEY_FIELDS)) {
      for (const f of fields) {
        const rows = GUIDES[kind]?.steps[f.step]?.shot.rows ?? [];
        expect(rows.some((x) => x.kind === "field" && x.mark?.includes("Copy this")), `${kind} ${f.name}`).toBe(true);
      }
    }
  });

  it("switches on a WhatsApp message and fills its blanks", async () => {
    const sent = open([app("whatsapp", "WhatsApp", { status: "connected", connected_at: "2026-12-20", whatsapp: WA })]);
    fireEvent.click(await screen.findByRole("button", { name: "Manage WhatsApp" }, LAZY));
    fireEvent.click(await screen.findByRole("switch", { name: /did not pick up/ }, LAZY));
    fireEvent.click(screen.getByRole("combobox", { name: "WhatsApp template" }));
    fireEvent.click(screen.getByRole("option", { name: "missed_call (en)", hidden: true })); // jsdom hides popovers
    expect(screen.getByText("Hi {{1}}. {{2}}")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("combobox", { name: "Fill {{2}} with" }));
    fireEvent.click(screen.getByRole("option", { name: "My own words", hidden: true })); // jsdom hides popovers
    fireEvent.change(screen.getByLabelText("Words for {{2}}"), { target: { value: "Call us back" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /My customers agreed/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]?.body).toEqual({
      messages: { ...WA.messages, missed: { enabled: true, template: "missed_call", language: "en", params: ["customer_name", "text:Call us back"] } },
      team_number: "",
      opt_in_confirmed: true,
    });
  });
});
