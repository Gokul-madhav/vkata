import { apiRequest } from "./client";
import { filterQuery } from "./calls";

/** Shapes of apps/api/app/modules/followups/router.py (Phase 8). */

export interface FollowUpItem {
  id: string;
  kind: string;
  status: "open" | "done" | "cancelled";
  priority: "low" | "normal" | "high";
  details: string;
  requested_time: string | null;
  notes: string;
  source: string;
  due_at: string | null;
  assigned_to: string | null;
  assignee_name: string | null;
  call_id: string | null;
  contact_id: string | null;
  contact_name: string | null;
  to_masked: string | null;
  /** The whole number, for people who may call (agent and above); else null. */
  phone?: string | null;
  campaign_id: string | null;
  campaign_name: string | null;
  callback_at: string | null;
  callback_call_id: string | null;
  callback_status: string | null;
  created_at: string;
}

export interface FollowUpPage {
  items: FollowUpItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface Assignee {
  user_id: string;
  name: string;
  role: string;
}

export interface FollowUpQuery {
  status?: string;
  kind?: string;
  assigned?: string;
  due?: string;
  page?: number;
}

export const listFollowUps = (q: FollowUpQuery = {}) =>
  apiRequest<FollowUpPage>("GET", `/api/v1/followups${filterQuery({ ...q })}`);

export const listAssignees = () => apiRequest<Assignee[]>("GET", "/api/v1/followups/assignees");

export interface NewFollowUp {
  call_id?: string;
  contact_id?: string;
  kind: "callback" | "send_information" | "book_slot";
  details: string;
  due_at: string | null;
}

export const createFollowUp = (body: NewFollowUp) => apiRequest<FollowUpItem>("POST", "/api/v1/followups", { body });

export const updateFollowUp = (
  id: string,
  body: Partial<Pick<FollowUpItem, "status" | "priority" | "notes" | "due_at" | "assigned_to">>,
) => apiRequest<FollowUpItem>("PATCH", `/api/v1/followups/${id}`, { body });

export const scheduleCallback = (id: string, at: string) =>
  apiRequest<FollowUpItem>("POST", `/api/v1/followups/${id}/callback`, { body: { at } });
