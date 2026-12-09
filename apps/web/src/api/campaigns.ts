import { apiRequest, newRequestId } from "./client";
import type { Purpose } from "./contacts";
import type { Page } from "./orgs";

export type CampaignStatus = "draft" | "scheduled" | "running" | "paused" | "stopping" | "stopped" | "completed";
export type RetryOutcome = "no_answer" | "busy" | "failed";

export const CAMPAIGN_STATUS_LABELS: Record<CampaignStatus, string> = {
  draft: "Draft",
  scheduled: "Scheduled",
  running: "Running",
  paused: "Paused",
  stopping: "Stopping",
  stopped: "Stopped",
  completed: "Completed",
};

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

export const OUTCOME_LABELS: Record<string, string> = {
  completed: "Completed",
  no_answer: "No answer",
  busy: "Busy",
  failed: "Failed",
  cancelled: "Cancelled",
  blocked_compliance: "Blocked (compliance)",
};

export interface Progress {
  total: number;
  queued: number;
  active: number;
  done: number;
  blocked: number;
  cancelled: number;
  outcomes: Record<string, number>;
  calls_in_flight: number;
}

export interface CampaignSummary {
  id: string;
  name: string;
  status: CampaignStatus;
  call_category: Purpose;
  agent_id: string;
  agent_name: string;
  agent_version_no: number | null;
  priority: number;
  progress: Progress;
  start_at: string | null;
  launched_at: string | null;
  created_at: string;
}

export interface Audience {
  all: boolean;
  tags: string[];
}

export interface CampaignFields {
  name: string;
  description: string;
  agent_id: string;
  phone_number_id: string | null;
  call_category: Purpose;
  content_category: string | null;
  audience: Audience;
  timezone: string;
  window_start: string;
  window_end: string;
  weekdays: number[];
  max_concurrent: number;
  max_attempts: number;
  retry_interval_min: number;
  retry_on: RetryOutcome[];
  priority: number;
}

export interface Campaign extends CampaignSummary, Omit<CampaignFields, "call_category"> {
  agent_version_id: string;
  phone_number: string | null;
  stopped_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface Reason {
  code: string;
  message: string;
}

export interface Preflight {
  ready: boolean;
  campaign_reasons: Reason[];
  audience_total: number;
  audience_checked: number;
  callable_now: number;
  blocked: Record<string, number>;
  temporary: string[];
  window: { start: string; end: string };
}

export interface LaunchResult {
  campaign: Campaign;
  jobs_created: number;
}

export const listCampaigns = () => apiRequest<Page<CampaignSummary>>("GET", "/api/v1/campaigns?limit=100");
export const getCampaign = (id: string) => apiRequest<Campaign>("GET", `/api/v1/campaigns/${id}`);
export const createCampaign = (body: CampaignFields) =>
  apiRequest<Campaign>("POST", "/api/v1/campaigns", { body });
export const updateCampaign = (id: string, body: Partial<CampaignFields> & { refresh_agent_version?: boolean }) =>
  apiRequest<Campaign>("PATCH", `/api/v1/campaigns/${id}`, { body });
export const deleteCampaign = (id: string) => apiRequest<undefined>("DELETE", `/api/v1/campaigns/${id}`);
export const preflight = (id: string) => apiRequest<Preflight>("GET", `/api/v1/campaigns/${id}/preflight`);
export const duplicateCampaign = (id: string) => apiRequest<Campaign>("POST", `/api/v1/campaigns/${id}/duplicate`);

/** Start and schedule carry an Idempotency-Key, so a double click or a retry launches once. */
export const startCampaign = (id: string, key = newRequestId()) =>
  apiRequest<LaunchResult>("POST", `/api/v1/campaigns/${id}/start`, { headers: { "Idempotency-Key": key } });
export const scheduleCampaign = (id: string, startAt: string, key = newRequestId()) =>
  apiRequest<LaunchResult>("POST", `/api/v1/campaigns/${id}/schedule`, {
    body: { start_at: startAt },
    headers: { "Idempotency-Key": key },
  });
export const campaignAction = (id: string, action: "pause" | "resume" | "stop") =>
  apiRequest<Campaign>("POST", `/api/v1/campaigns/${id}/${action}`, action === "stop" ? { body: {} } : {});

/** Live campaign view (Phase 8): a single-use ticket, then a WebSocket of snapshots. */
export interface LiveCall {
  id: string;
  to_masked: string;
  status: string;
  attempt_no: number;
  dispatched_at: string | null;
  answered_at: string | null;
  ended_at: string | null;
  duration_s: number | null;
}

export interface LiveSnapshot {
  type: "snapshot";
  campaign: { id: string; name: string; status: string };
  calls_by_status: Record<string, number>;
  contacts_by_status: Record<string, number>;
  counts: { queued: number; ringing: number; in_progress: number; completed: number; not_connected: number };
  live_calls: LiveCall[];
  recent_calls: LiveCall[];
}

export const getLiveTicket = (id: string) =>
  apiRequest<{ ticket: string; ws_path: string; expires_in_s: number }>("POST", `/api/v1/campaigns/${id}/live-ticket`);
