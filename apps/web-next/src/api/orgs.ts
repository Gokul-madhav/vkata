import type { Role } from "./auth";
import { apiRequest } from "./client";

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Org {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  recording_retention_days: number;
  transcript_retention_days: number;
  created_at: string;
}

export interface Member {
  id: string;
  organization_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
}

export type InvitationStatus = "pending" | "expired" | "accepted" | "revoked";

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  status: InvitationStatus;
  expires_at: string;
  created_at: string;
}

export interface InvitationPreview {
  organization_name: string;
  email: string;
  role: Role;
  status: InvitationStatus;
  expires_at: string;
}

export const createOrg = (name: string, timezone: string) =>
  apiRequest<Org>("POST", "/api/v1/orgs", { body: { name, timezone } });
export const getCurrentOrg = () =>
  apiRequest<Org>("GET", "/api/v1/orgs/current");
export const updateCurrentOrg = (
  changes: Partial<Pick<Org, "name" | "timezone">>,
) => apiRequest<Org>("PATCH", "/api/v1/orgs/current", { body: changes });

export const listMembers = () =>
  apiRequest<Page<Member>>("GET", "/api/v1/orgs/current/members?limit=200");
export const changeRole = (id: string, role: Role) =>
  apiRequest<Member>("PATCH", `/api/v1/orgs/current/members/${id}`, {
    body: { role },
  });
export const removeMember = (id: string) =>
  apiRequest<undefined>("DELETE", `/api/v1/orgs/current/members/${id}`);

export const listInvitations = () =>
  apiRequest<Page<Invitation>>(
    "GET",
    "/api/v1/orgs/current/invitations?limit=200",
  );
export const createInvitation = (email: string, role: Role) =>
  apiRequest<Invitation>("POST", "/api/v1/orgs/current/invitations", {
    body: { email, role },
  });
export const revokeInvitation = (id: string) =>
  apiRequest<undefined>("DELETE", `/api/v1/orgs/current/invitations/${id}`);

export const previewInvitation = (token: string) =>
  apiRequest<InvitationPreview>("POST", "/api/v1/invitations/preview", {
    body: { token },
    auth: false,
  });
export const acceptInvitation = (token: string) =>
  apiRequest<Member>("POST", "/api/v1/invitations/accept", { body: { token } });
