import { apiRequest, setAccessToken } from "./client";

export type Role = "viewer" | "agent" | "manager" | "admin" | "owner";
export const ROLES: Role[] = ["viewer", "agent", "manager", "admin", "owner"];

export function atLeast(role: Role, minimum: Role): boolean {
  return ROLES.indexOf(role) >= ROLES.indexOf(minimum);
}

/** Mirrors the server rule: owners grant any role, admins up to admin. */
export function assignableRoles(actor: Role): Role[] {
  if (actor === "owner") return ROLES;
  if (actor === "admin") return ROLES.filter((r) => r !== "owner");
  return [];
}

export interface Membership {
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  role: Role;
}

export interface Me {
  user: { id: string; email: string; full_name: string; email_verified: boolean };
  memberships: Membership[];
  /** The vkata operator (PLATFORM_ADMIN_EMAILS): sees the Admin screens. */
  platform_admin?: boolean;
}

interface Tokens {
  access_token: string;
  expires_in: number;
}

export async function login(email: string, password: string): Promise<void> {
  const t = await apiRequest<Tokens>("POST", "/api/v1/auth/login", { body: { email, password }, auth: false });
  setAccessToken(t.access_token);
}

export interface RegisterInput {
  email: string;
  password: string;
  full_name: string;
  /** Left out by an invited person, who joins the inviting business instead. */
  organization_name?: string;
  invite_token?: string;
}

export async function register(input: RegisterInput): Promise<void> {
  const t = await apiRequest<Tokens>("POST", "/api/v1/auth/register", { body: input, auth: false });
  setAccessToken(t.access_token);
}

export interface FirebaseSignUp {
  full_name?: string;
  organization_name?: string;
  invite_token?: string;
  email?: string;
}

/** Swap a Firebase ID token for a Vakta session. A new account first answers
 * `signup_details_needed` (details.missing lists the fields to ask for). */
export async function firebaseSignIn(id_token: string, extra: FirebaseSignUp = {}): Promise<void> {
  const t = await apiRequest<Tokens>("POST", "/api/v1/auth/firebase", { body: { id_token, ...extra }, auth: false });
  setAccessToken(t.access_token);
}

export async function logout(): Promise<void> {
  try {
    await apiRequest<undefined>("POST", "/api/v1/auth/logout", { auth: false });
  } finally {
    setAccessToken(null);
  }
}

export const getMe = () => apiRequest<Me>("GET", "/api/v1/auth/me");
export const verifyEmail = (token: string) =>
  apiRequest<undefined>("POST", "/api/v1/auth/verify-email", { body: { token } });
export const resendVerification = () => apiRequest<undefined>("POST", "/api/v1/auth/resend-verification");
export const forgotPassword = (email: string) =>
  apiRequest<undefined>("POST", "/api/v1/auth/forgot-password", { body: { email }, auth: false });
export const resetPassword = (token: string, password: string) =>
  apiRequest<undefined>("POST", "/api/v1/auth/reset-password", { body: { token, password }, auth: false });
