import { apiRequest } from "./client";
import { filterQuery } from "./calls";

/** Shapes of apps/api/app/modules/integrations/router.py (Phase 9). No stored credential is
 *  ever returned: a webhook secret comes back once, when created or rotated. */

export const EVENT_TYPES = [
  "lead.interested",
  "call.analyzed",
  "call.completed",
  "call.missed",
  "followup.created",
  "information.requested",
  "appointment.booked",
  "appointment.updated",
] as const;
export type EventType = (typeof EVENT_TYPES)[number];
/** The events a Google Sheet row has columns for. */
export const SHEET_EVENTS: readonly EventType[] = ["call.completed", "call.analyzed", "followup.created"];

export interface Endpoint {
  id: string;
  url: string;
  description: string;
  events: EventType[];
  active: boolean;
  secret_hint: string;
  created_at: string;
  last_delivery_status: string | null;
  last_delivery_at: string | null;
}

export interface EndpointCreated extends Endpoint {
  secret: string;
}

export interface Delivery {
  id: string;
  event_id: string;
  event_type: string;
  target: string;
  endpoint_id: string | null;
  integration_id: string | null;
  status: "pending" | "retrying" | "succeeded" | "failed";
  attempts: number;
  next_attempt_at: string | null;
  last_status_code: number | null;
  last_error: string | null;
  response_ms: number | null;
  delivered_at: string | null;
  replay_of: string | null;
  created_at: string;
  call_id: string | null;
  followup_id: string | null;
}

export interface DeliveryPage {
  items: Delivery[];
  total: number;
  page: number;
  page_size: number;
}

export const MESSAGE_NAMES = ["details", "appointment", "missed", "team"] as const;
export type MessageName = (typeof MESSAGE_NAMES)[number];

/** `params` fill {{1}}, {{2}}… in order: a field name, or "text:" and fixed words. */
export interface WhatsAppMessage {
  enabled: boolean;
  template: string;
  language: string;
  params: string[];
}

export interface WhatsAppSettings {
  messages: Record<MessageName, WhatsAppMessage>;
  team_number: string;
  opt_in_confirmed: boolean;
}

export interface WhatsAppState extends WhatsAppSettings {
  phone_number: string;
  verified_name: string;
  fields: Record<string, string[]>;
}

export interface WhatsAppTemplate {
  name: string;
  language: string;
  text: string;
  blanks: number;
}

export interface IntegrationState {
  /** null = never connected. */
  id: string | null;
  kind: string;
  title: string;
  description: string;
  status: "connected" | "error" | "disconnected";
  account_email: string | null;
  spreadsheet_url: string | null;
  include_phone: boolean;
  events: EventType[];
  last_error: string | null;
  last_delivery_at: string | null;
  connected_at: string | null;
  whatsapp?: WhatsAppState | null;
  /** Google apps: the address to add to the business's OAuth client. */
  redirect_url?: string | null;
  /** Google apps: this business saved its client already, so connecting needs no keys. */
  has_client?: boolean;
}

export const listEndpoints = () => apiRequest<Endpoint[]>("GET", "/api/v1/webhooks/endpoints");
export const createEndpoint = (body: { url: string; description: string; events: EventType[] }) =>
  apiRequest<EndpointCreated>("POST", "/api/v1/webhooks/endpoints", { body });
export const updateEndpoint = (id: string, body: Partial<Pick<Endpoint, "url" | "description" | "events" | "active">>) =>
  apiRequest<Endpoint>("PATCH", `/api/v1/webhooks/endpoints/${id}`, { body });
export const deleteEndpoint = (id: string) => apiRequest<null>("DELETE", `/api/v1/webhooks/endpoints/${id}`);
export const rotateSecret = (id: string) => apiRequest<EndpointCreated>("POST", `/api/v1/webhooks/endpoints/${id}/rotate-secret`);
export const sendTestEvent = (id: string) => apiRequest<Delivery>("POST", `/api/v1/webhooks/endpoints/${id}/test`);
export const listDeliveries = (q: { status?: string; page?: number; page_size?: number; integration_id?: string; endpoint_id?: string } = {}) =>
  apiRequest<DeliveryPage>("GET", `/api/v1/webhooks/deliveries${filterQuery({ ...q })}`);
export const replayDelivery = (id: string) => apiRequest<Delivery>("POST", `/api/v1/webhooks/deliveries/${id}/replay`);

export const listIntegrations = () => apiRequest<IntegrationState[]>("GET", "/api/v1/integrations");
/** /integrations/{slug}: "google_sheets" is "google-sheets" in the address. */
const at = (kind: string, rest = "") => `/api/v1/integrations/${kind.replace("_", "-")}${rest}`;
/** No keys: use the ones this business saved before. */
export const connectGoogle = (kind: string, keys: Record<string, string> = {}) =>
  apiRequest<{ authorize_url: string }>("POST", at(kind, "/connect"), { body: keys });
export const connectWithKey = (kind: string, body: Record<string, string>) => apiRequest<IntegrationState>("POST", at(kind, "/connect"), { body });
export const updateApp = (kind: string, body: { events?: EventType[]; include_phone?: boolean }) =>
  apiRequest<IntegrationState>("PATCH", at(kind), { body });
export const disconnectApp = (kind: string) => apiRequest<IntegrationState>("DELETE", at(kind));
export const listTemplates = () => apiRequest<WhatsAppTemplate[]>("GET", at("whatsapp", "/templates"));
export const saveMessages = (body: WhatsAppSettings) => apiRequest<IntegrationState>("PUT", at("whatsapp", "/messages"), { body });
export const testMessage = (message: MessageName) => apiRequest<null>("POST", at("whatsapp", "/test"), { body: { message } });
