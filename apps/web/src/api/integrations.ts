import { apiRequest } from "./client";
import { filterQuery } from "./calls";

/** Shapes of apps/api/app/modules/integrations/router.py (Phase 9). No stored credential is
 *  ever returned: a webhook secret comes back once, when created or rotated. */

export const EVENT_TYPES = ["call.completed", "call.analyzed", "followup.created"] as const;
export type EventType = (typeof EVENT_TYPES)[number];

export const EVENT_LABELS: Record<EventType, string> = {
  "call.completed": "Call ended",
  "call.analyzed": "Call analysed (outcome, intent, summary)",
  "followup.created": "Follow-up created",
};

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

export interface IntegrationState {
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
  redirect_url?: string | null;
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
export const listDeliveries = (q: { status?: string; page?: number } = {}) =>
  apiRequest<DeliveryPage>("GET", `/api/v1/webhooks/deliveries${filterQuery({ ...q })}`);
export const replayDelivery = (id: string) => apiRequest<Delivery>("POST", `/api/v1/webhooks/deliveries/${id}/replay`);

export const listIntegrations = () => apiRequest<IntegrationState[]>("GET", "/api/v1/integrations");
/** The business's own Google OAuth client; no keys = the ones it saved before. */
export const connectSheets = (keys: { client_id?: string; client_secret?: string }) =>
  apiRequest<{ authorize_url: string }>("POST", "/api/v1/integrations/google-sheets/connect", { body: keys });
export const updateSheets = (body: { events?: EventType[]; include_phone?: boolean }) =>
  apiRequest<IntegrationState>("PATCH", "/api/v1/integrations/google-sheets", { body });
export const disconnectSheets = () => apiRequest<IntegrationState>("DELETE", "/api/v1/integrations/google-sheets");
