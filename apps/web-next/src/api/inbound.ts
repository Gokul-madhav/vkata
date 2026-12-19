import { apiRequest } from "./client";

/** Shapes of apps/api/app/modules/inbound/router.py (incoming calls). */

export interface InboundNumber {
  id: string;
  e164: string;
  label: string;
  series: string;
  status: "active" | "inactive";
  /** The agent that answers this number now, if any. */
  answered_by: string | null;
  answered_by_name: string | null;
}

export interface InboundState {
  agent_published: boolean;
  numbers: InboundNumber[];
  answering: string[];
  connection: { ok: boolean; message: string; checked_at: string | null; failed: Record<string, string> };
  test_mode: boolean;
  /** The monthly "Incoming calls" add-on. */
  addon_required: boolean;
  addon_active: boolean;
  addon_until: string | null;
}

const base = (agentId: string) => `/api/v1/agents/${agentId}/inbound`;

export const getInbound = (agentId: string) => apiRequest<InboundState>("GET", base(agentId));
export const setInboundNumbers = (agentId: string, phone_number_ids: string[]) =>
  apiRequest<InboundState>("PUT", base(agentId), { body: { phone_number_ids } });
export const reconnectInbound = (agentId: string) => apiRequest<InboundState>("POST", `${base(agentId)}/connect`);
