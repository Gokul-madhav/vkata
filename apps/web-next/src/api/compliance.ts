import { apiRequest } from "./client";

export type KycStatus = "not_started" | "submitted" | "approved" | "rejected";
export type HeaderStatus = "not_required" | "pending" | "approved" | "rejected";

export interface ComplianceProfile {
  kyc_status: KycStatus;
  kyc_document_type: "gst" | "cin" | "udyam" | null;
  kyc_reference: string | null;
  /** Why the Vakta team rejected the documents. */
  kyc_reject_reason?: string | null;
  a2p_declaration_status: "not_declared" | "confirmed";
  a2p_declared_at: string | null;
  a2p_declaration_ref: string | null;
  dlt_pe_id: string | null;
  dlt_tm_id: string | null;
  is_bfsi: boolean;
  bfsi_regulator: "rbi" | "irdai" | "sebi" | "pfrda" | null;
  calling_window_start: string | null;
  calling_window_end: string | null;
  updated_at?: string | null;
}

export interface PhoneNumber {
  id: string;
  e164: string;
  label: string;
  provider: string;
  series: "140" | "1600" | "1601" | "landline" | "other";
  allowed_categories: string[];
  dlt_header_status: HeaderStatus;
  /** Why the Vakta team rejected this number. */
  reject_reason?: string | null;
  a2p_declared: boolean;
  status: "active" | "inactive";
  created_at: string;
}

export interface ComplianceReference {
  content_categories: { key: string; code: number; label: string }[];
  series: Record<string, string[]>;
  reasons: Record<string, string>;
  platform_window: { start: string; end: string };
  consent_validity: { promotional_days: number; service_days: number; transactional_minutes: number };
  allow_landline_commercial: boolean;
  require_dlt_consent_registration: boolean;
  dnd_mode: string;
  /** KYC and DLT headers are approved by the Vakta team, not the business. */
  platform_review?: boolean;
}

export const SERIES_LABELS: Record<PhoneNumber["series"], string> = {
  "140": "140 series (promotional)",
  "1600": "1600 series (BFSI / government service)",
  "1601": "1601 series (service)",
  landline: "Landline",
  other: "Not allowed",
};

export const KYC_LABELS: Record<KycStatus, string> = {
  not_started: "Not started",
  submitted: "Submitted",
  approved: "Approved",
  rejected: "Rejected",
};

export const getProfile = () => apiRequest<ComplianceProfile>("GET", "/api/v1/compliance/profile");
export const putProfile = (body: Omit<ComplianceProfile, "updated_at" | "kyc_reject_reason">) =>
  apiRequest<ComplianceProfile>("PUT", "/api/v1/compliance/profile", { body });
export const getReference = () => apiRequest<ComplianceReference>("GET", "/api/v1/compliance/reference");
export const listNumbers = () => apiRequest<PhoneNumber[]>("GET", "/api/v1/phone-numbers");
export const createNumber = (body: {
  number: string;
  label: string;
  a2p_declared: boolean;
  dlt_header_status?: HeaderStatus | null;
}) => apiRequest<PhoneNumber>("POST", "/api/v1/phone-numbers", { body });
/** Unlink a number from this business (it can then be added to another one). */
export const removeNumber = (id: string) => apiRequest<undefined>("DELETE", `/api/v1/phone-numbers/${id}`);
export const updateNumber = (
  id: string,
  body: Partial<Pick<PhoneNumber, "label" | "a2p_declared" | "dlt_header_status" | "status">>,
) => apiRequest<PhoneNumber>("PATCH", `/api/v1/phone-numbers/${id}`, { body });
