/** Typed fetch wrapper for the vkata API. Base URL comes from VITE_API_BASE_URL at build time.
 *
 * Auth model (docs/api-contract.md):
 * - The access token lives only in memory (never localStorage), and is sent as a Bearer token.
 * - The refresh token is an httpOnly cookie scoped to /api/v1/auth; JS never sees it.
 * - On a 401 the client refreshes once and retries. Refreshes are single-flight within a tab and
 *   serialised across tabs (Web Locks), because the server treats a reused refresh token as theft.
 * - The selected org goes in X-Org-Id; the server checks it against membership.
 */
import i18n from "../i18n";

export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(
  /\/+$/,
  "",
);

/** The api's error envelope: { error: { code, message, details?, request_id } }. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, requestId: string | null, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; request_id?: string | null; details?: unknown };
}

export interface RequestOptions {
  signal?: AbortSignal;
  /** Treat these non-2xx statuses as data (e.g. 503 from /ready carries a useful body). */
  acceptStatuses?: number[];
}

export interface ApiRequestOptions extends RequestOptions {
  body?: unknown;
  /** Send the access token and retry once after a refresh on 401 (default true). */
  auth?: boolean;
  /** Extra request headers (e.g. Idempotency-Key). */
  headers?: Record<string, string>;
}

export function newRequestId(): string {
  return crypto.randomUUID().replaceAll("-", "");
}

// ---- session state (memory only) ----

let accessToken: string | null = null;
let currentOrgId: string | null = null;
const sessionEndedListeners = new Set<() => void>();

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function hasAccessToken(): boolean {
  return accessToken !== null;
}

export function setCurrentOrgId(id: string | null): void {
  currentOrgId = id;
}

/** Called when a refresh fails: the user must sign in again. */
export function onSessionEnded(listener: () => void): () => void {
  sessionEndedListeners.add(listener);
  return () => sessionEndedListeners.delete(listener);
}

interface TokenResponse {
  access_token: string;
  expires_in: number;
}

let refreshInFlight: Promise<boolean> | null = null;

async function doRefresh(): Promise<boolean> {
  const requestId = newRequestId();
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { Accept: "application/json", "X-Request-ID": requestId },
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the API. Is it running?", requestId);
  }
  // The server is restarting or busy: that says nothing about the session, so keep it.
  if (res.status >= 500 || res.status === 429) throw await toError(res, requestId);
  if (!res.ok) {
    accessToken = null;
    return false;
  }
  accessToken = ((await res.json()) as TokenResponse).access_token;
  return true;
}

/** Get a new access token from the refresh cookie. Returns whether the user is signed in; throws
 * when the server can't be asked (no connection, or it is down). */
export function refreshAccessToken(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
      return locks ? await locks.request("vkata-refresh", doRefresh) : await doRefresh();
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

// ---- requests ----

async function send(method: string, path: string, options: ApiRequestOptions, requestId: string) {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...options.headers,
    "X-Request-ID": requestId,
  };
  // FormData (file uploads): the browser sets the multipart Content-Type with its boundary.
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (options.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (options.auth !== false && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (currentOrgId) headers["X-Org-Id"] = currentOrgId;
  try {
    return await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: options.body === undefined ? undefined : isForm ? (options.body as FormData) : JSON.stringify(options.body),
      signal: options.signal,
      // The refresh cookie is scoped to /api/v1/auth, so only those calls need credentials.
      credentials: path.startsWith("/api/v1/auth/") ? "include" : "same-origin",
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(0, "network_error", "Cannot reach the API. Is it running?", requestId);
  }
}

async function sendWithRefresh(method: string, path: string, options: ApiRequestOptions, requestId: string) {
  let response = await send(method, path, options, requestId);
  if (response.status === 401 && options.auth !== false && accessToken !== null) {
    if (await refreshAccessToken()) {
      response = await send(method, path, options, requestId);
    } else {
      sessionEndedListeners.forEach((l) => l());
    }
  }
  return response;
}

async function toError(response: Response, requestId: string): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  const err = (body as ErrorEnvelope | null)?.error;
  return new ApiError(
    response.status,
    err?.code ?? "http_error",
    err?.message ?? `Request failed (${response.status})`,
    err?.request_id ?? response.headers.get("X-Request-ID") ?? requestId,
    err?.details,
  );
}

/** A file from an authenticated endpoint (the Bearer token can't ride on a plain link). */
export async function apiDownload(path: string): Promise<Blob> {
  const requestId = newRequestId();
  const response = await sendWithRefresh("GET", path, {}, requestId);
  if (!response.ok) throw await toError(response, requestId);
  return response.blob();
}

/** Hand a Blob to the browser as a download. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** What the api writes over deleted personal data, in words. */
const MARKS: Record<string, string> = { "[erased]": "common.erasedText", "[deleted: too old]": "common.expiredText" };
const inWords = (_key: string, value: unknown) =>
  typeof value === "string" && Object.hasOwn(MARKS, value) ? i18n.t(MARKS[value] as string) : value;

export async function apiRequest<T>(method: string, path: string, options: ApiRequestOptions = {}): Promise<T> {
  const requestId = newRequestId();
  const response = await sendWithRefresh(method, path, options, requestId);
  if (response.status === 204) return undefined as T;
  const body: unknown = await response
    .text()
    .then((text) => JSON.parse(text, inWords) as unknown)
    .catch(() => null);
  if (response.ok || options.acceptStatuses?.includes(response.status)) {
    return body as T;
  }
  const err = (body as ErrorEnvelope | null)?.error;
  throw new ApiError(
    response.status,
    err?.code ?? "http_error",
    err?.message ?? `Request failed (${response.status})`,
    err?.request_id ?? response.headers.get("X-Request-ID") ?? requestId,
    err?.details,
  );
}

export function apiGet<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return apiRequest<T>("GET", path, options);
}

/** Human-readable lines for an error: policy problems, field errors, or the message.
 * Technical text (network failures, crashes, unexplained server errors) is replaced by plain words. */
export function errorLines(error: unknown): string[] {
  if (!(error instanceof ApiError)) {
    const technical = !(error instanceof Error) || /^(Type|Reference|Syntax|Range)Error$/.test(error.name);
    if (!technical) return [error.message];
    console.error(error);
    return [i18n.t("errorPage.serverBody")];
  }
  if (error.status === 0) return [i18n.t("errorPage.offlineBody")];
  if (error.status >= 500 && ["http_error", "internal_error"].includes(error.code)) return [i18n.t("errorPage.serverBody")];
  const d = error.details;
  if (Array.isArray(d) && d.every((x) => typeof x === "string")) return d as string[];
  // Compliance blockers: { reasons: [{ code, message }] } (campaign start/schedule).
  const reasons = (d as { reasons?: { message?: string }[] } | null)?.reasons;
  if (Array.isArray(reasons) && reasons.length > 0) {
    return [error.message, ...reasons.map((r) => r.message ?? "Blocked")];
  }
  if (Array.isArray(d)) {
    return (d as { loc?: unknown[]; msg?: string; type?: string }[]).map((x) => {
      // Our own sentences ("Not a valid Indian phone number") say what is wrong by themselves.
      if (x.type === "value_error" && x.msg) return x.msg;
      const name = x.loc?.filter((p) => typeof p === "string" && p !== "body").at(-1) as string | undefined;
      const field = name && `${name.charAt(0).toUpperCase()}${name.slice(1).replaceAll("_", " ")}`;
      // "String should have at least 6 characters" -> "must have at least 6 characters"
      const msg = x.msg?.replace(/^(?:String|Input|List) should /, "must ");
      return field ? `${field}: ${msg ?? "invalid"}` : (msg ?? "Invalid value");
    });
  }
  return [error.message];
}
