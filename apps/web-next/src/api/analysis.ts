import { apiRequest } from "./client";

/** Shapes of apps/api/app/modules/analysis/router.py (Phase 7). */

export interface Evidence {
  seq: number;
  quote: string;
}

export interface AnalysisField {
  name: string;
  /** Shown value: the latest human correction, else the AI value. */
  value: unknown;
  ai_value: unknown;
  confidence: number | null;
  evidence: Evidence[];
  corrected: boolean;
}

export interface AnalysisCorrection {
  id: string;
  field: string;
  ai_value: unknown;
  corrected_value: unknown;
  note: string;
  corrected_by: string | null;
  created_at: string;
}

export interface Objection {
  type: string;
  detail: string;
  evidence: Evidence[];
}

export interface CallAnalysis {
  status: "not_analysed" | "pending" | "done" | "failed";
  source: "llm" | "telephony" | "rules" | null;
  model: string | null;
  prompt_version: string | null;
  analysed_at: string | null;
  error: string | null;
  fields: AnalysisField[];
  objections: Objection[];
  summary: {
    short?: string;
    customer_requirements?: string[];
    key_points?: string[];
    next_steps?: string[];
  };
  dropped_evidence: number;
  corrections: AnalysisCorrection[];
}

/** Allowed values per correctable field (mirror of analysis/schema.py). */
export const FIELD_OPTIONS: Record<string, string[] | null> = {
  outcome: [
    "interested",
    "not_interested",
    "callback_requested",
    "meeting_scheduled",
    "no_answer",
    "busy",
    "failed",
    "no_speech",
    "other",
  ],
  buying_intent: ["high", "medium", "low", "unknown"],
  sentiment: ["positive", "neutral", "negative", "mixed"],
  engagement: ["high", "medium", "low"],
  qualification: ["qualified", "not_qualified", "needs_review"],
  next_action: ["follow_up", "schedule_meeting", "send_information", "transfer_to_human", "no_action"],
  satisfaction_score: null,
  summary: null,
};

export const FIELD_LABELS: Record<string, string> = {
  outcome: "Outcome",
  buying_intent: "Buying intent",
  sentiment: "Sentiment",
  satisfaction_score: "Satisfaction (0–100)",
  engagement: "Engagement",
  qualification: "Qualification",
  next_action: "Next action",
  summary: "Summary",
};

export const getAnalysis = (callId: string) =>
  apiRequest<CallAnalysis>("GET", `/api/v1/calls/${callId}/analysis`);

export const correctAnalysis = (callId: string, body: { field: string; value: unknown; note: string }) =>
  apiRequest<CallAnalysis>("POST", `/api/v1/calls/${callId}/analysis/corrections`, { body });

export const rerunAnalysis = (callId: string) =>
  apiRequest<CallAnalysis>("POST", `/api/v1/calls/${callId}/analysis/rerun`);
