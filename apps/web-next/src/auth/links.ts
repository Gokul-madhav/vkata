/** Helpers for the links in auth emails and redirects. */

export const PASSWORD_MIN = 10;
export const PASSWORD_HINT = "At least 10 characters. A few unrelated words make a strong password.";

/** Reads `#token=…`. Email links carry tokens in the fragment so they never reach server logs
 * or Referer headers. */
export function tokenFromHash(hash: string): string | null {
  const value = new URLSearchParams(hash.replace(/^#/, "")).get("token");
  return value && value.length >= 10 ? value : null;
}

/** Only same-site paths: `next=//evil.com` or `next=https://…` would be an open redirect. */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/";
}

export function withNext(path: string, next: string | null): string {
  return next ? `${path}?next=${encodeURIComponent(next)}` : path;
}

const VERIFY_KEY = "vkata-verify-token";

/** The link that confirms an email works only when signed in: it waits here meanwhile. */
export function stashVerifyToken(token: string): void {
  try {
    sessionStorage.setItem(VERIFY_KEY, token);
  } catch {
    // storage blocked: the user can reopen the email link after signing in
  }
}

export function stashedVerifyToken(): string | null {
  try {
    return sessionStorage.getItem(VERIFY_KEY);
  } catch {
    return null;
  }
}

export function clearVerifyToken(): void {
  try {
    sessionStorage.removeItem(VERIFY_KEY);
  } catch {
    // ignore
  }
}

const INVITE_KEY = "vkata-invite-token";

/** Keeps an invitation token across the sign-in / sign-up detour (this tab only). */
export function stashInviteToken(token: string): void {
  try {
    sessionStorage.setItem(INVITE_KEY, token);
  } catch {
    // storage blocked: the user can reopen the email link after signing in
  }
}

export function stashedInviteToken(): string | null {
  try {
    return sessionStorage.getItem(INVITE_KEY);
  } catch {
    return null;
  }
}

export function clearInviteToken(): void {
  try {
    sessionStorage.removeItem(INVITE_KEY);
  } catch {
    // ignore
  }
}
