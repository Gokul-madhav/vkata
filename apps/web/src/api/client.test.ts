import { describe, expect, it, vi } from "vitest";

import { ApiError, apiGet } from "./client";

function mockFetch(status: number, body: unknown, headers: Record<string, string> = {}) {
  const fn = vi.fn(
    async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify(body), { status, headers }),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("apiGet", () => {
  it("returns JSON and sends a request id", async () => {
    const fetchMock = mockFetch(200, { ok: true });
    await expect(apiGet("/health")).resolves.toEqual({ ok: true });
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit | undefined;
    const headers = init?.headers as Record<string, string>;
    expect(headers["X-Request-ID"]).toMatch(/^[0-9a-f]{32}$/);
  });

  it("turns the error envelope into an ApiError", async () => {
    mockFetch(404, { error: { code: "not_found", message: "Not Found", request_id: "req-1" } });
    const err = await apiGet("/nope").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 404, code: "not_found", requestId: "req-1" });
  });

  it("reports an unreachable api as a network error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(apiGet("/health")).rejects.toMatchObject({ code: "network_error", status: 0 });
  });

  it("can accept a non-2xx status as data", async () => {
    mockFetch(503, { status: "error" });
    await expect(apiGet("/ready", { acceptStatuses: [503] })).resolves.toEqual({ status: "error" });
  });
});
