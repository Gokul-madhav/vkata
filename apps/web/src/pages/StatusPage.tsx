import { useCallback, useEffect, useState } from "react";

import { ApiError, API_BASE_URL } from "../api/client";
import {
  getSystemStatus,
  type ServiceStatus,
  type SystemStatus,
} from "../api/system";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card, Skeleton } from "../components/ui/Card";
import { PageHeader } from "../components/ui/Page";

const REFRESH_MS = 15_000;

type State =
  | { kind: "loading" }
  | { kind: "error"; error: ApiError | Error }
  | { kind: "ready"; data: SystemStatus; at: Date };

function ServiceCard({ service }: { service: ServiceStatus }) {
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">{service.name}</h2>
          <p className="text-xs text-muted">
            {service.version ? `v${service.version}` : "version unknown"}
          </p>
        </div>
        <Badge tone={service.status === "ok" ? "ok" : "bad"}>
          {service.status === "ok" ? "Healthy" : "Unhealthy"}
        </Badge>
      </div>
      {service.detail && (
        <p className="mt-3 text-sm text-bad">Unreachable: {service.detail}</p>
      )}
      {service.checks.length > 0 && (
        <ul className="mt-4 divide-y divide-line border-t border-line text-sm">
          {service.checks.map((c) => (
            <li
              key={c.name}
              className="flex items-center justify-between gap-3 py-2"
            >
              <span>{c.name}</span>
              <span className="flex items-center gap-3 text-muted">
                {c.detail && <span className="truncate">{c.detail}</span>}
                {c.latency_ms != null && (
                  <span className="tabular-nums">{c.latency_ms} ms</span>
                )}
                <Badge tone={c.status === "ok" ? "ok" : "bad"}>
                  {c.status}
                </Badge>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function StatusPage() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [refreshing, setRefreshing] = useState(true);
  // Bumping `attempt` re-runs the fetch effect; the previous request is aborted on cleanup.
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    getSystemStatus({ signal: ctrl.signal })
      .then((data) => setState({ kind: "ready", data, at: new Date() }))
      .catch((e: unknown) => {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setState({
          kind: "error",
          error: e instanceof Error ? e : new Error(String(e)),
        });
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setRefreshing(false);
      });
    return () => ctrl.abort();
  }, [attempt]);

  const refresh = useCallback(() => {
    setRefreshing(true);
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const timer = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  return (
    <section aria-labelledby="status-title">
      <div className="mb-6">
        <PageHeader
          id="status-title"
          title="System status"
          description="Readiness of the api (Postgres, Redis) and the voice-engine. Refreshes every 15 s."
          actions={
            <Button onClick={refresh} disabled={refreshing}>
              {refreshing ? "Checking…" : "Refresh"}
            </Button>
          }
        />
      </div>

      {state.kind === "loading" && (
        <div
          className="grid gap-4 md:grid-cols-2"
          aria-busy="true"
          aria-label="Loading status"
        >
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
        </div>
      )}

      {state.kind === "error" && (
        <Card role="alert" className="border-bad">
          <h2 className="font-semibold text-bad">Could not load status</h2>
          <p className="mt-1 text-sm">{state.error.message}</p>
          <p className="mt-1 text-xs text-muted">
            API: {API_BASE_URL}
            {state.error instanceof ApiError && state.error.requestId
              ? ` · request ${state.error.requestId}`
              : ""}
          </p>
          <Button className="mt-4" variant="primary" onClick={refresh}>
            Try again
          </Button>
        </Card>
      )}

      {state.kind === "ready" && (
        <>
          <div
            className={`mb-4 rounded-xl px-4 py-3 text-sm font-medium ${
              state.data.status === "ok"
                ? "bg-ok-bg text-ok"
                : "bg-warn-bg text-warn"
            }`}
          >
            {state.data.status === "ok"
              ? "All services healthy"
              : "Some services are unhealthy"}
            <span className="ml-2 font-normal opacity-80">
              · checked {state.at.toLocaleTimeString()}
            </span>
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {state.data.services.map((s) => (
              <ServiceCard key={s.name} service={s} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}
