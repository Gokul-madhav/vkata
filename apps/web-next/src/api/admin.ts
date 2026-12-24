import { apiRequest } from "./client";
import type {
  ComplianceProfile,
  HeaderStatus,
  KycStatus,
  PhoneNumber,
} from "./compliance";

/** Shapes of apps/api/app/modules/platform_admin/router.py (platform admin only). */

export interface AdminOrg {
  id: string;
  name: string;
  slug: string;
  created_at: string;
  owner_email: string | null;
  plan_code: string;
  plan_name: string;
  credits_used: number;
  credits_limit: number;
  agents: number;
  agents_limit: number;
  /** This business's own limit (null = the plan's). */
  agents_limit_own: number | null;
  /** A bought plan ends then (null = no end). */
  paid_until: string | null;
  kyc_status: KycStatus;
  a2p_declaration_status: "not_declared" | "confirmed";
  numbers: number;
  numbers_waiting: number;
  members: number;
  /** The incoming-calls add-on is paid until (null = never bought). */
  inbound_until: string | null;
}

export interface AdminAddonPrice {
  code: string;
  name: string;
  rupees: number;
  days: number;
  required: boolean;
}

export interface AdminOrgDetail {
  org: AdminOrg;
  profile: ComplianceProfile;
  numbers: PhoneNumber[];
  refunds: AdminRefund[];
}

/** A purchase paid back through Razorpay, in part or in full. */
export interface AdminRefund {
  id: string;
  kind: string;
  pack: string;
  credits: number;
  credits_taken_back: number;
  amount_paise: number;
  refunded_paise: number;
  refunded_at: string;
  payment_id: string | null;
}

export interface AdminNumber extends PhoneNumber {
  organization_id: string;
  organization_name: string;
}

export interface AdminSummary {
  businesses: number;
  users: number;
  kyc_waiting: number;
  numbers: number;
  numbers_waiting: number;
  platform: Record<string, string | number | boolean>;
}

export interface AdminPlan {
  code: string;
  name: string;
  minutes_per_month: number;
  max_concurrent_calls: number;
  max_agents: number;
  max_seats: number;
  price_inr_month: string;
  active: boolean;
  businesses: number;
}

export type PlanInput = Omit<AdminPlan, "businesses">;

export interface AdminPack {
  code: string;
  credits: number;
  rupees: number;
}

export interface NumberChange {
  label?: string;
  a2p_declared?: boolean;
  dlt_header_status?: HeaderStatus;
  status?: "active" | "inactive";
  /** Needed to reject: the business reads it. */
  reason?: string;
}

const A = "/api/v1/admin";

export const getAdminSummary = () =>
  apiRequest<AdminSummary>("GET", `${A}/summary`);
export const listAdminOrgs = () => apiRequest<AdminOrg[]>("GET", `${A}/orgs`);
export const getAdminOrg = (id: string) =>
  apiRequest<AdminOrgDetail>("GET", `${A}/orgs/${id}`);
export const reviewCompliance = (
  id: string,
  body: {
    kyc_status?: KycStatus;
    a2p_declaration_status?: "not_declared" | "confirmed";
    /** Needed to reject: the business reads it. */
    reason?: string;
  },
) =>
  apiRequest<ComplianceProfile>("PATCH", `${A}/orgs/${id}/compliance`, {
    body,
  });
export const setOrgPlan = (id: string, code: string) =>
  apiRequest<AdminOrg>("POST", `${A}/orgs/${id}/plan`, { body: { code } });
export const setAgentLimit = (id: string, max_agents: number | null) =>
  apiRequest<AdminOrg>("PUT", `${A}/orgs/${id}/agent-limit`, { body: { max_agents } });
export const grantCredits = (id: string, credits: number, note: string) =>
  apiRequest<AdminOrg>("POST", `${A}/orgs/${id}/credits`, {
    body: { credits, note },
  });
/** Set what this business has left now (up or down). */
export const setCreditsLeft = (id: string, credits_left: number, note: string) =>
  apiRequest<AdminOrg>("PUT", `${A}/orgs/${id}/credits`, {
    body: { credits_left, note },
  });
export const addOrgNumber = (
  id: string,
  body: {
    number: string;
    label?: string;
    a2p_declared?: boolean;
    dlt_header_status?: HeaderStatus;
  },
) => apiRequest<PhoneNumber>("POST", `${A}/orgs/${id}/numbers`, { body });
export const editOrgNumber = (
  orgId: string,
  numberId: string,
  body: NumberChange,
) =>
  apiRequest<PhoneNumber>("PATCH", `${A}/orgs/${orgId}/numbers/${numberId}`, {
    body,
  });
export const removeOrgNumber = (orgId: string, numberId: string) =>
  apiRequest<undefined>("DELETE", `${A}/orgs/${orgId}/numbers/${numberId}`);
export const listAdminNumbers = () =>
  apiRequest<AdminNumber[]>("GET", `${A}/numbers`);
export const listAdminPlans = () =>
  apiRequest<AdminPlan[]>("GET", `${A}/plans`);
export const createAdminPlan = (body: PlanInput) =>
  apiRequest<AdminPlan>("POST", `${A}/plans`, { body });
export const updateAdminPlan = (
  code: string,
  body: Partial<Omit<PlanInput, "code">>,
) => apiRequest<AdminPlan>("PATCH", `${A}/plans/${code}`, { body });
export const getAdminPacks = () =>
  apiRequest<{ packs: AdminPack[]; saved: boolean }>(
    "GET",
    `${A}/credit-packs`,
  );
export const saveAdminPacks = (packs: AdminPack[]) =>
  apiRequest<{ packs: AdminPack[]; saved: boolean }>(
    "PUT",
    `${A}/credit-packs`,
    { body: { packs } },
  );
export interface ModelChoice {
  provider: string;
  model: string;
}
export type ProviderRole = "stt" | "llm" | "tts";
export interface AdminProviders {
  chosen: Record<ProviderRole, ModelChoice>;
  options: Record<ProviderRole, (ModelChoice & { label: string })[]>;
}
/** The models that run every business's calls. */
export const getAdminProviders = () => apiRequest<AdminProviders>("GET", `${A}/providers`);
export const saveAdminProviders = (body: AdminProviders["chosen"]) =>
  apiRequest<AdminProviders>("PUT", `${A}/providers`, { body });
export const listAdminAddons = () => apiRequest<AdminAddonPrice[]>("GET", `${A}/addons`);
export const saveAdminAddon = (code: string, rupees: number, days: number) =>
  apiRequest<AdminAddonPrice>("PUT", `${A}/addons/${code}`, { body: { rupees, days } });
export const grantAddon = (orgId: string, code: string, days: number, note: string) =>
  apiRequest<AdminOrg>("POST", `${A}/orgs/${orgId}/addons`, { body: { code, days, note } });
