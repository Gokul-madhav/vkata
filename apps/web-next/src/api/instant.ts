import { apiRequest } from "./client";

/** Shapes of apps/api/app/modules/instant (instant leads: a lead page or the owner's own site,
 * then a call a few minutes after each lead). */

export type SourceMode = "undecided" | "page" | "own_site";
export type AfterHours = "call_later" | "hold" | "skip";
export type LeadStatus = "scheduled" | "held" | "skipped" | "waiting" | "duplicate";

export interface PageItem {
  title: string;
  text: string;
}

export type PageStyle = "fresh" | "bold" | "elegant" | "warm" | "minimal";
export type FormField = "email" | "city" | "best_time" | "service" | "budget" | "message";

/** What the owner tells us before the page is written (kept on the page for a rebuild). */
export interface PageBrief {
  business_name: string;
  what_you_do: string;
  customers: string;
  location: string;
  strengths: string;
  offers: string;
  style: PageStyle;
  accent: string;
  form_fields: FormField[];
  ask_question: boolean;
}

export interface LeadPage {
  business_name: string;
  tagline?: string;
  headline: string;
  subheadline: string;
  about: string;
  highlights: PageItem[];
  services: PageItem[];
  faqs: { q: string; a: string }[];
  steps?: PageItem[];
  cta_title?: string;
  cta_text?: string;
  form_title: string;
  form_note: string;
  button_label: string;
  question: { label: string; options: string[] } | null;
  location: string;
  accent: string;
  style?: PageStyle;
  form_fields?: FormField[];
  brief?: PageBrief | null;
}

export interface PageMedia {
  logo: string | null;
  photos: string[];
}

export interface InstantSetup {
  agent_id: string;
  live: boolean;
  source_mode: SourceMode;
  call_category: "service" | "transactional" | "promotional";
  delay_s: number;
  after_hours: AfterHours;
  window_start: string;
  window_end: string;
  weekdays: number[];
  max_attempts: number;
  retry_interval_min: number;
  phone_number_id: string | null;
  campaign_id: string | null;
  business_name: string;
  consent_text: string;
  page: LeadPage | null;
  page_built_at: string | null;
  page_credits: number;
  media: PageMedia;
  /** Pictures are at `${API_BASE_URL}${page_path}/img/${id}`. */
  page_path: string;
  page_url: string;
  intake_url: string;
  intake_key: string;
  blockers: { code: string; message: string }[];
  agent_published: boolean;
}

export type InstantUpdate = Partial<
  Pick<
    InstantSetup,
    | "source_mode"
    | "call_category"
    | "delay_s"
    | "after_hours"
    | "window_start"
    | "window_end"
    | "weekdays"
    | "max_attempts"
    | "retry_interval_min"
    | "phone_number_id"
    | "business_name"
    | "consent_text"
  >
> & { page?: LeadPage };

export interface Lead {
  id: string;
  source: "page" | "webhook" | "test";
  name: string;
  phone_e164: string | null;
  fields: Record<string, string>;
  status: LeadStatus;
  reason: string;
  call_at: string | null;
  call_id: string | null;
  call_status: string | null;
  contact_id: string | null;
  created_at: string;
}

const base = (agentId: string) => `/api/v1/agents/${agentId}/instant`;

export const getInstant = (agentId: string) => apiRequest<InstantSetup>("GET", base(agentId));
export const updateInstant = (agentId: string, body: InstantUpdate) =>
  apiRequest<InstantSetup>("PUT", base(agentId), { body });
export const setInstantLive = (agentId: string, live: boolean) =>
  apiRequest<InstantSetup>("POST", `${base(agentId)}/live`, { body: { live } });
export const buildLeadPage = (agentId: string, brief?: PageBrief, notes = "") =>
  apiRequest<InstantSetup>("POST", `${base(agentId)}/page/build`, { body: { notes, brief } });
export const editLeadPage = (agentId: string, request: string) =>
  apiRequest<InstantSetup>("POST", `${base(agentId)}/page/edit`, { body: { request } });
export const uploadPageMedia = (agentId: string, file: File, kind: "logo" | "photo") => {
  const body = new FormData();
  body.append("file", file);
  body.append("kind", kind);
  return apiRequest<InstantSetup>("POST", `${base(agentId)}/media`, { body });
};
export const removePageMedia = (agentId: string, imageId: string) =>
  apiRequest<InstantSetup>("DELETE", `${base(agentId)}/media/${imageId}`);
export const coverPageMedia = (agentId: string, imageId: string) =>
  apiRequest<InstantSetup>("POST", `${base(agentId)}/media/${imageId}/cover`);
export const rotateIntakeKey = (agentId: string) => apiRequest<InstantSetup>("POST", `${base(agentId)}/key`);
export const sendTestLead = (agentId: string, body: { name: string; phone: string; consent: boolean }) =>
  apiRequest<Lead>("POST", `${base(agentId)}/test-lead`, { body });
export const callLeadNow = (agentId: string, leadId: string) =>
  apiRequest<Lead>("POST", `${base(agentId)}/leads/${leadId}/call`);
export const listLeads = (agentId: string) => apiRequest<Lead[]>("GET", `${base(agentId)}/leads?limit=50`);
