import { dateTime } from "../lib/format";
import { apiRequest } from "./client";

/** Shapes of apps/api/app/modules/calls/schemas.py. */

export interface CallSummary {
  id: string;
  campaign_id: string | null;
  contact_id: string | null;
  attempt_no: number;
  provider: string;
  /** inbound: the person called us, and to_masked is the caller. */
  direction?: "inbound" | "outbound";
  to_masked: string;
  status: string;
  outcome: string | null;
  queued_at: string;
  /** When it was dialled; while it waits, when it is due. */
  called_at: string;
  answered_at: string | null;
  ended_at: string | null;
  duration_s: number | null;
  billed_duration_s: number | null;
}

export interface CallEvent {
  from_status: string | null;
  to_status: string;
  source: string;
  reason: string;
  ignored: boolean;
  occurred_at: string;
}

export interface Webhook {
  id: string;
  event_type: string;
  signature_valid: boolean;
  received_at: string;
  processed_at: string | null;
  process_error: string | null;
  payload: Record<string, unknown>;
}

export interface Recording {
  id: string;
  status: string;
  duration_s: number | null;
  size_bytes: number | null;
  attempts: number;
  last_error: string | null;
  stored: boolean;
}

export interface TranscriptSegment {
  seq: number;
  speaker: string;
  text: string;
  language: string | null;
  start_ms: number | null;
  end_ms: number | null;
  interrupted: boolean;
}

export interface TurnMetric {
  turn_no: number;
  vad_stop_ms: number | null;
  stt_final_ms: number | null;
  turn_detect_ms: number | null;
  llm_first_token_ms: number | null;
  tts_first_byte_ms: number | null;
  total_ms: number;
}

export interface Usage {
  metric: string;
  quantity: string;
  unit: string;
  source: string;
}

/** What the call cost, in rupees (api: calls/costs.py). Decimals arrive as strings. */
export interface CostLine {
  key: string;
  label: string;
  detail: string;
  amount_inr: string;
  /** billed: the provider's own charge; estimate: usage x list price; share: hosting share */
  basis: "billed" | "estimate" | "share" | "unpriced";
}

export interface CallCost {
  lines: CostLine[];
  total_inr: string;
  total_usd: string;
  per_minute_inr: string | null;
  usd_inr: string;
  notes: string[];
}

export function formatInr(
  value: string | number | null | undefined,
  digits = 2,
): string {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  return Number.isFinite(n) ? `₹${n.toFixed(digits)}` : "—";
}

export interface FollowUp {
  id: string;
  kind: string;
  status: string;
  details: string;
  requested_time: string | null;
  created_at: string;
}

export interface CallDetail extends CallSummary {
  agent_version_id: string;
  from_e164: string | null;
  to_e164: string | null;
  provider_call_id: string | null;
  provider_request_id: string | null;
  hangup_cause: string | null;
  hangup_source: string | null;
  cost_amount: string | null;
  cost_currency: string | null;
  error: Record<string, unknown> | null;
  blocked_reasons: string[];
  events: CallEvent[];
  webhooks: Webhook[];
  recordings: Recording[];
  end_reason: string | null;
  transcript: TranscriptSegment[];
  turn_metrics: TurnMetric[];
  usage: Usage[];
  followups: FollowUp[];
  /** Booked in the calendar by the agent on this call (organization time). */
  appointments?: { id: string; date: string; time: string; status: string; name: string; details: string }[];
  contact: { id: string; name: string } | null;
  campaign: { id: string; name: string } | null;
  agent: { id: string; name: string; version_no: number } | null;
  cost: CallCost | null;
}

export const LIVE_STATUSES = [
  "queued",
  "validating",
  "initiating",
  "ringing",
  "answered",
  "in_progress",
];

/** Filters shared by the call history and analytics (Phase 8). Empty values are ignored. */
export interface CallFilters {
  date_from?: string;
  date_to?: string;
  campaign_id?: string;
  agent_id?: string;
  status?: string;
  outcome?: string;
  intent?: string;
  sentiment?: string;
  direction?: "inbound" | "outbound";
}

export function filterQuery(
  f: Record<string, string | number | undefined>,
): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(f))
    if (v !== undefined && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

export interface CallListItem extends CallSummary {
  contact_name: string | null;
  campaign_name: string | null;
  agent_id: string | null;
  agent_name: string | null;
  analysis_outcome: string | null;
  buying_intent: string | null;
  sentiment: string | null;
  cost_inr: string | null;
  /** The analysis summary, once the call is analysed. */
  summary?: string | null;
  /** Why a failed or blocked call never reached the person. */
  reason?: string;
  /** The phone company's own words, when the api sends them in the list. */
  hangup_cause?: string | null;
}

/** The quick views of the calls page, besides "all". */
export const CALL_VIEWS = ["live", "interested", "unanswered", "incoming", "problems"] as const;
export type CallView = (typeof CALL_VIEWS)[number];

/** How many calls each view holds, and the headline numbers, for the same filters. */
export type CallViews = Record<"all" | CallView | "answered" | "talk_s", number> & {
  /** Picked up out of the calls we dialled: the same number as in Analytics. */
  answer_rate?: number | null;
};

export const getCallViews = (f: CallFilters & { q?: string } = {}) =>
  apiRequest<CallViews>("GET", `/api/v1/calls/views${filterQuery({ ...f })}`);

export interface CallPage {
  items: CallListItem[];
  total: number;
  page: number;
  page_size: number;
}

export const listCalls = (
  f: CallFilters & {
    q?: string;
    view?: CallView;
    sort?: string;
    page?: number;
    page_size?: number;
  } = {},
) => apiRequest<CallPage>("GET", `/api/v1/calls${filterQuery({ ...f })}`);

export const getCall = (id: string) =>
  apiRequest<CallDetail>("GET", `/api/v1/calls/${id}`);

export const getRecordingUrl = (callId: string, recordingId: string) =>
  apiRequest<{ url: string; expires_in_s: number }>(
    "GET",
    `/api/v1/calls/${callId}/recordings/${recordingId}/url`,
  );

export const placeTestCall = (body: {
  agent_id: string;
  to: string;
  phone_number_id?: string | null;
  /** Needed for a number that isn't a saved test number: the person agreed to this call. */
  consent_confirmed?: boolean;
}) => apiRequest<CallSummary>("POST", "/api/v1/calls/test", { body });

export function statusTone(status: string): "ok" | "bad" | "warn" | "neutral" {
  if (status === "completed") return "ok";
  if (
    [
      "failed",
      "blocked",
      "cancelled",
      "no_answer",
      "busy",
      "rejected",
    ].includes(status)
  )
    return "bad";
  if (LIVE_STATUSES.includes(status)) return "warn";
  return "neutral";
}

export function humanize(value: string): string {
  const s = value.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function formatDateTime(iso: string | null): string {
  return dateTime(iso);
}

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return "—";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m ? `${m}m ${s}s` : `${s}s`;
}

export interface TestNumber {
  id: string;
  e164: string;
  label: string;
  consent_note: string;
  created_at: string;
}

export const listTestNumbers = () =>
  apiRequest<TestNumber[]>("GET", "/api/v1/test-numbers");

export const addTestNumber = (body: {
  number: string;
  label: string;
  consent_note: string;
  consent_confirmed: boolean;
}) => apiRequest<TestNumber>("POST", "/api/v1/test-numbers", { body });

export const removeTestNumber = (id: string) =>
  apiRequest<undefined>("DELETE", `/api/v1/test-numbers/${id}`);
