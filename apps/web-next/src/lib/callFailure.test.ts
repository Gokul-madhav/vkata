import { describe, expect, it } from "vitest";

import { failureCode, readableReason } from "./callFailure";

const failed = (hangup_cause: string | null, message?: string) => failureCode({ status: "failed", hangup_cause, error: message ? { message } : null });

describe("why a call failed", () => {
  it.each([
    ["Internal Error From Carrier", "carrier"],
    ["Busy Line", "busy"],
    ["Ring Timeout Reached", "noAnswer"],
    ["Error Reaching Answer URL", "app"],
    ["Rejected", "rejected"],
    ["Something new", "unknown"],
    [null, "unknown"],
  ])("%s means %s", (cause, code) => {
    expect(failed(cause)).toBe(code);
  });

  it("reads the api's own error before the phone company's cause", () => {
    expect(failed("Rejected", "the voice stream never started")).toBe("app");
  });

  it("has nothing to say about a call that went through or was stopped by a rule", () => {
    expect(failureCode({ status: "completed" })).toBeNull();
    expect(failureCode({ status: "blocked_compliance" })).toBeNull();
  });

  it("shows a finished sentence as it is, never machine text", () => {
    expect(readableReason("The phone company refused the call.")).toBe("The phone company refused the call.");
    expect(readableReason("plivo 400: {\"error\": \"x\"}")).toBeNull();
    expect(readableReason("DIAL_ALLOWLIST")).toBeNull();
  });
});
