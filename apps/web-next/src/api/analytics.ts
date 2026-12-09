import { apiRequest } from "./client";
import { filterQuery, type CallFilters } from "./calls";

/** Shape of GET /api/v1/analytics/summary (apps/api/app/modules/analytics/service.py). */

export interface GroupStats {
  id: string | null;
  name: string;
  calls: number;
  dialled: number;
  answered: number;
  successful: number;
  positive: number;
  answer_rate: number | null;
  avg_duration_s: number | null;
}

export interface AnalyticsSummary {
  totals: {
    calls: number;
    dialled: number;
    answered: number;
    successful: number;
    failed: number;
    no_answer: number;
    busy: number;
    answer_rate: number | null;
    success_rate: number | null;
    avg_duration_s: number | null;
    total_minutes: number;
  };
  outcomes: Record<string, number>;
  intent: Record<string, number>;
  sentiment: Record<string, number>;
  satisfaction: { buckets: { from: number; to: number; calls: number }[]; average: number | null; calls: number };
  latency: { p50_ms: number | null; p95_ms: number | null; turns: number };
  cost: { total: string; per_call: string | null; calls_with_cost: number; currencies: string[] };
  by_campaign: GroupStats[];
  by_agent: GroupStats[];
  trend: { bucket: "day" | "week" | "month"; points: { period: string; calls: number; answered: number; successful: number }[] };
  followups: { open: number; overdue: number; due_today: number; unassigned: number };
  filters: { timezone: string };
}

export const getAnalytics = (f: CallFilters & { bucket?: string } = {}) =>
  apiRequest<AnalyticsSummary>("GET", `/api/v1/analytics/summary${filterQuery({ ...f })}`);
