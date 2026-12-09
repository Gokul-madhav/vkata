import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { json, mockApi, renderApp } from "../test/app";

const healthy = {
  status: "ok",
  services: [
    {
      name: "api",
      status: "ok",
      version: "0.1.0",
      latency_ms: null,
      detail: null,
      checks: [
        { name: "postgres", status: "ok", latency_ms: 2.1, detail: null },
        { name: "redis", status: "ok", latency_ms: 0.9, detail: null },
      ],
    },
    { name: "voice-engine", status: "ok", version: "0.1.0", latency_ms: 4, detail: null, checks: [] },
  ],
};

describe("StatusPage", () => {
  it("shows every service as healthy", async () => {
    mockApi({ "GET /api/v1/system/status": () => json(healthy) });
    renderApp("/status");
    expect(await screen.findByText("All services healthy")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "api" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "voice-engine" })).toBeInTheDocument();
    expect(screen.getByText("postgres")).toBeInTheDocument();
  });

  it("shows a degraded banner and the failing service", async () => {
    const degraded = {
      status: "degraded",
      services: [
        healthy.services[0],
        { name: "voice-engine", status: "error", version: null, latency_ms: null, detail: "ConnectError", checks: [] },
      ],
    };
    mockApi({ "GET /api/v1/system/status": () => json(degraded) });
    renderApp("/status");
    expect(await screen.findByText("Some services are unhealthy")).toBeInTheDocument();
    expect(screen.getByText("Unreachable: ConnectError")).toBeInTheDocument();
  });

  it("shows an error with retry when the api is down", async () => {
    mockApi({
      "GET /api/v1/system/status": () => {
        throw new TypeError("Failed to fetch");
      },
    });
    renderApp("/status");
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the API");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
