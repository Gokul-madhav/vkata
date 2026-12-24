/** Why a call did not become a conversation, as a short code. The words for each code (what
 * happened, and what to do) are in the translations under `callFailure.<code>`.
 *
 * Two sources: the phone company's hang-up cause (Plivo's names, see the api's
 * telephony/plivo/events.py) and the api's own error text when the call was never dialled. */
export type FailureCode =
  | "carrier"
  | "invalid"
  | "unreachable"
  | "rejected"
  | "barred"
  | "callerId"
  | "noAnswer"
  | "busy"
  | "app"
  | "balance"
  | "crowded"
  | "notAllowed"
  | "refused"
  | "phoneDown"
  | "cutOff"
  | "cancelled"
  | "unknown";

export interface CallProblemInput {
  status: string;
  hangup_cause?: string | null;
  error?: Record<string, unknown> | null;
  /** The list's own field: the same text as `error.message`, when there is one. */
  reason?: string;
}

const has = (text: string, ...parts: string[]) => parts.some((p) => text.includes(p));

function fromCause(cause: string): FailureCode | null {
  const c = cause.toLowerCase().replace(/[^a-z]/g, "");
  if (!c) return null;
  if (has(c, "answerurl", "answerxml", "endofxml", "streamfail")) return "app";
  if (has(c, "ringtimeout", "noanswer", "requesttimeout")) return "noAnswer";
  if (has(c, "busy")) return "busy";
  if (has(c, "invaliddestination", "unallocated", "invalidnumber", "numberchanged")) return "invalid";
  if (has(c, "outofservice", "notregistered", "absent", "unreachable")) return "unreachable";
  if (has(c, "callerid")) return "callerId";
  if (has(c, "barred", "spam", "dnd")) return "barred";
  if (has(c, "reject", "decline")) return "rejected";
  if (has(c, "balance", "insufficient")) return "balance";
  if (has(c, "concurren", "limitexceeded", "ratelimit")) return "crowded";
  if (has(c, "cancel")) return "cancelled";
  if (has(c, "carrier", "network", "congestion", "forbidden", "internalerror", "temporaryfailure", "noroute")) return "carrier";
  return null;
}

function fromMessage(message: string): FailureCode | null {
  const m = message.toLowerCase();
  if (!m) return null;
  if (has(m, "dial_allowlist", "test numbers first")) return "notAllowed";
  if (has(m, "voice stream never started")) return "app";
  if (has(m, "past its time limit")) return "cutOff";
  if (has(m, "balance", "insufficient", "credit")) return "balance";
  if (/\b429\b/.test(m) || has(m, "too many", "concurren")) return "crowded";
  if (has(m, "unreachable", "outcome unknown", "no record of the call") || /^\w+ 5\d\d\b/.test(m)) return "phoneDown";
  if (has(m, "caller id", "'from'", "from number", "src ")) return "callerId";
  if (has(m, "'to'", "destination", "invalid number", "number rejected")) return "invalid";
  if (/^\w+ 4\d\d\b/.test(m)) return "refused";
  return null;
}

/** The API may also send a finished sentence (compliance messages, newer causes): show it as is. */
export function readableReason(text: string | null | undefined): string | null {
  if (!text || fromMessage(text)) return null;
  return /[a-z] [a-z]/i.test(text) && /[.!]$/.test(text.trim()) && !/https?:|[{}_]/.test(text) ? text.trim() : null;
}

/** null: the call went through, is still going on, or was stopped by the calling rules. */
export function failureCode(c: CallProblemInput): FailureCode | null {
  if (c.status === "no_answer") return "noAnswer";
  if (c.status === "busy") return "busy";
  if (c.status !== "failed") return null;
  const message = typeof c.error?.message === "string" ? c.error.message : (c.reason ?? "");
  return fromMessage(message) ?? fromCause(c.hangup_cause ?? "") ?? "unknown";
}
