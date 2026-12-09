import { apiGet, type RequestOptions } from "./client";

export type CheckStatus = "ok" | "error";

export interface DependencyCheck {
  name: string;
  status: CheckStatus;
  latency_ms: number | null;
  detail: string | null;
}

export interface ServiceStatus {
  name: string;
  status: CheckStatus;
  version: string | null;
  checks: DependencyCheck[];
  latency_ms: number | null;
  detail: string | null;
}

export interface SystemStatus {
  status: "ok" | "degraded";
  services: ServiceStatus[];
}

/** GET /api/v1/system/status: api readiness plus the voice-engine as seen from the api. */
export function getSystemStatus(options?: RequestOptions): Promise<SystemStatus> {
  return apiGet<SystemStatus>("/api/v1/system/status", options);
}
