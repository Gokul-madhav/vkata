import { apiDownload, apiRequest } from "./client";
import type { Page } from "./orgs";

export type Purpose = "promotional" | "service" | "transactional";
export type ConsentSource = "web_form" | "ivr" | "paper" | "verbal_recorded" | "dlt" | "import" | "other";
export type ContactStatus = "active" | "do_not_call" | "erased";

export const PURPOSE_LABELS: Record<Purpose, string> = {
  promotional: "Promotional",
  service: "Service",
  transactional: "Transactional",
};

export const SOURCE_LABELS: Record<ConsentSource, string> = {
  web_form: "Website form",
  ivr: "IVR / missed call",
  paper: "Signed paper form",
  verbal_recorded: "Recorded verbal consent",
  dlt: "DLT consent register",
  import: "Imported list",
  other: "Other",
};

export const STATUS_LABELS: Record<ContactStatus, string> = {
  active: "Active",
  do_not_call: "Do not call",
  erased: "Erased",
};

export interface ContactSummary {
  id: string;
  phone_e164: string | null;
  name: string;
  status: ContactStatus;
  tags: string[];
  language: string;
  suppressed: boolean;
  consent_purposes: Purpose[];
  created_at: string;
}

export interface Consent {
  id: string;
  purpose: Purpose;
  source: string;
  captured_at: string;
  expires_at: string;
  evidence_ref: string;
  dlt_registered: boolean;
  dlt_consent_ref: string | null;
  revoked_at: string | null;
  revoked_reason: string | null;
  created_at: string;
  valid: boolean;
}

export interface Contact extends ContactSummary {
  email: string | null;
  timezone: string;
  custom_fields: Record<string, string | number | boolean>;
  source: string;
  updated_at: string;
  consents: Consent[];
}

export interface ContactInput {
  phone?: string;
  name?: string;
  email?: string | null;
  language?: string;
  timezone?: string;
  tags?: string[];
  custom_fields?: Record<string, string | number | boolean>;
  status?: "active" | "do_not_call";
}

export interface ConsentInput {
  purpose: Purpose;
  source: ConsentSource;
  evidence_ref: string;
  captured_at?: string;
  dlt_registered?: boolean;
  dlt_consent_ref?: string | null;
}

export interface TimelineItem {
  at: string;
  kind: "audit" | "consent" | "call" | "call_event";
  title: string;
  detail: Record<string, unknown>;
}

export interface OptOutResult {
  suppressed: boolean;
  consents_revoked: number;
  calls_cancelled: number;
}

export interface Suppression {
  id: string;
  phone_e164: string;
  reason: "opt_out" | "complaint" | "manual" | "erasure" | "invalid";
  source: string;
  note: string;
  created_at: string;
}

export interface ContactFilters {
  q?: string;
  tag?: string;
  status?: "active" | "do_not_call" | "";
  consent?: Purpose | "";
  cursor?: string | null;
  limit?: number;
}

function query(params: Record<string, string | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const listContacts = (f: ContactFilters = {}) =>
  apiRequest<Page<ContactSummary>>(
    "GET",
    `/api/v1/contacts${query({ q: f.q, tag: f.tag, status: f.status, consent: f.consent, cursor: f.cursor, limit: String(f.limit ?? 50) })}`,
  );
export const listTags = () => apiRequest<{ tag: string; count: number }[]>("GET", "/api/v1/contacts/tags");
export const getContact = (id: string) => apiRequest<Contact>("GET", `/api/v1/contacts/${id}`);
export const createContact = (body: ContactInput) => apiRequest<Contact>("POST", "/api/v1/contacts", { body });
export const updateContact = (id: string, body: ContactInput) =>
  apiRequest<Contact>("PATCH", `/api/v1/contacts/${id}`, { body });
export const deleteContact = (id: string) => apiRequest<undefined>("DELETE", `/api/v1/contacts/${id}`);
export const eraseContact = (id: string) => apiRequest<undefined>("POST", `/api/v1/contacts/${id}/erase`);
export const contactTimeline = (id: string) =>
  apiRequest<TimelineItem[]>("GET", `/api/v1/contacts/${id}/timeline`);
export const addConsent = (id: string, body: ConsentInput) =>
  apiRequest<Consent>("POST", `/api/v1/contacts/${id}/consents`, { body });
export const revokeConsent = (id: string, consentId: string, reason: string) =>
  apiRequest<Consent>("POST", `/api/v1/contacts/${id}/consents/${consentId}/revoke`, { body: { reason } });
export const optOut = (id: string, note = "") =>
  apiRequest<OptOutResult>("POST", `/api/v1/contacts/${id}/opt-out`, { body: { note } });

export const listSuppressions = (q = "") =>
  apiRequest<Page<Suppression>>("GET", `/api/v1/suppressions${query({ q, limit: "100" })}`);
export const addSuppression = (body: { phone: string; reason: "opt_out" | "complaint" | "manual"; note: string }) =>
  apiRequest<OptOutResult>("POST", "/api/v1/suppressions", { body });
/** Erases whoever has this number, also after their contact was deleted. `found`: we held something. */
export const eraseByPhone = (phone: string) => apiRequest<{ found: boolean }>("POST", "/api/v1/contacts/erase-by-phone", { body: { phone } });
/** `reason` (at least 3 letters) is kept in the audit log. */
export const removeSuppression = ({ id, reason }: { id: string; reason: string }) =>
  apiRequest<undefined>("POST", `/api/v1/suppressions/${id}/remove`, { body: { reason } });

// ---- imports ----

export const IMPORT_TARGETS = [
  { key: "phone", label: "Phone number (required)" },
  { key: "name", label: "Name" },
  { key: "email", label: "Email" },
  { key: "language", label: "Language" },
  { key: "timezone", label: "Time zone" },
  { key: "tags", label: "Tags (separated by , ; or |)" },
  { key: "consent_captured_at", label: "Consent date" },
] as const;
export type ImportTarget = (typeof IMPORT_TARGETS)[number]["key"];

export interface ColumnMapping {
  fields: Partial<Record<ImportTarget, string>>;
  custom_fields: Record<string, string>;
}

export interface ContactImport {
  id: string;
  filename: string;
  file_format: "csv" | "xlsx";
  size_bytes: number;
  status: "uploaded" | "importing" | "completed" | "failed";
  columns: string[];
  rows_total: number;
  rows_created: number;
  rows_updated: number;
  rows_skipped: number;
  rows_failed: number;
  has_error_report: boolean;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface UploadedImport extends ContactImport {
  suggested_mapping: ColumnMapping | null;
  sample: string[][];
}

export interface PreviewRow {
  row: number;
  action: "create" | "update" | "skip" | "error";
  phone: string | null;
  name: string;
  tags: string[];
  errors: string[];
}

export interface ImportPreview {
  counts: { total: number; create: number; update: number; skip: number; error: number };
  rows: PreviewRow[];
}

export interface ImportOptions {
  mapping: ColumnMapping;
  on_duplicate: "skip" | "update";
  tags: string[];
  consent: { purpose: Purpose; source: ConsentSource; evidence_ref: string; dlt_registered: boolean } | null;
}

export function uploadImport(file: File) {
  const form = new FormData();
  form.append("file", file);
  return apiRequest<UploadedImport>("POST", "/api/v1/contact-imports", { body: form });
}
export const getImport = (id: string) => apiRequest<ContactImport>("GET", `/api/v1/contact-imports/${id}`);
export const listImports = () => apiRequest<Page<ContactImport>>("GET", "/api/v1/contact-imports?limit=20");
export const previewImport = (id: string, mapping: ColumnMapping, onDuplicate: "skip" | "update") =>
  apiRequest<ImportPreview>("POST", `/api/v1/contact-imports/${id}/preview`, {
    body: { mapping, on_duplicate: onDuplicate },
  });
export const confirmImport = (id: string, body: ImportOptions) =>
  apiRequest<ContactImport>("POST", `/api/v1/contact-imports/${id}/confirm`, { body });
export const downloadImportErrors = (id: string) => apiDownload(`/api/v1/contact-imports/${id}/errors.csv`);
