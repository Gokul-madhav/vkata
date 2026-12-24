import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router";

import { getSystemStatus, type ServiceStatus } from "../api/system";
import { useAuth } from "../auth/AuthProvider";
import { Button, Card, ErrorState, LoadingBlock, PageHeader, StatusPill, cn, type Tone } from "../components/kit";
import { PHASES, phaseLabel, type PhaseStatus } from "../lib/phases";
import { timeOnly } from "../lib/format";

/** `technical`: names, versions and checks of the servers, for the platform admin only. */
function ServiceCard({ service, technical }: { service: ServiceStatus; technical: boolean }) {
  const { t } = useTranslation();
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">{technical ? service.name : t(`status.parts.${service.name}`, { defaultValue: service.name })}</h2>
          {technical && <p className="text-xs text-muted">{service.version ? `v${service.version}` : t("status.versionUnknown")}</p>}
        </div>
        <StatusPill tone={service.status === "ok" ? "ok" : "bad"}>{service.status === "ok" ? t("status.healthy") : t("status.unhealthy")}</StatusPill>
      </div>
      {technical && service.detail && <p className="mt-3 text-sm text-bad">{t("status.unreachable", { detail: service.detail })}</p>}
      {technical && service.checks.length > 0 && (
        <ul className="mt-4 divide-y divide-line border-t border-line text-sm">
          {service.checks.map((c) => (
            <li key={c.name} className="flex items-center justify-between gap-3 py-2">
              <span>{c.name}</span>
              <span className="flex items-center gap-3 text-muted">
                {c.detail && <span className="truncate">{c.detail}</span>}
                {c.latency_ms != null && <span className="tabular-nums">{c.latency_ms} ms</span>}
                <StatusPill tone={c.status === "ok" ? "ok" : "bad"}>{c.status}</StatusPill>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Readiness of the api (Postgres, Redis) and the voice-engine. */
export function StatusPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["system-status"], queryFn: ({ signal }) => getSystemStatus({ signal }), refetchInterval: 15_000 });
  const technical = Boolean(useAuth().me?.platform_admin);
  return (
    <>
      <PageHeader
        title={t("status.title")}
        subtitle={t("status.subtitle")}
        actions={
          <Button variant="secondary" icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => void q.refetch()} disabled={q.isFetching}>
            {q.isFetching ? t("status.checking") : t("status.refresh")}
          </Button>
        }
      />
      {q.isPending ? (
        <LoadingBlock rows={4} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <>
          <div className={cn("mb-4 rounded-card px-4 py-3 text-sm font-medium", q.data.status === "ok" ? "bg-ok-bg text-ok" : "bg-warn-bg text-warn")} role="status">
            {q.data.status === "ok" ? t("status.allHealthy") : t("status.someUnhealthy")}
            <span className="ml-2 font-normal opacity-80">· {t("status.checkedAt", { time: timeOnly(q.dataUpdatedAt) })}</span>
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {q.data.services.map((s) => (
              <ServiceCard key={s.name} service={s} technical={technical} />
            ))}
          </div>
        </>
      )}
    </>
  );
}

const TONE: Record<PhaseStatus, Tone> = { done: "ok", awaiting_approval: "warn", in_progress: "hot", planned: "neutral" };

/** Every phase of the build and where to test it (owner checklist; content is in English). */
export function PhasesPage() {
  const { t } = useTranslation();
  const { me } = useAuth();
  if (!me?.platform_admin) return <Navigate to="/" replace />;
  return (
    <>
      <PageHeader title={t("phases.title")} subtitle={t("phases.subtitle")} />
      <ol className="grid gap-4 lg:grid-cols-2">
        {PHASES.map((p) => (
          <li key={p.id}>
            <Card className={p.status === "planned" ? "opacity-80" : undefined}>
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded bg-surface-2 px-2 py-0.5 text-xs font-semibold tabular-nums">{phaseLabel(p.id)}</span>
                <h2 className="font-semibold">{p.name}</h2>
                <StatusPill tone={TONE[p.status]}>{t(`phases.status.${p.status}`)}</StatusPill>
              </div>
              <p className="mt-2 text-sm text-muted">{p.summary}</p>
              {p.checks.length > 0 ? (
                <ul className="mt-3 flex list-disc flex-col gap-1.5 pl-5 text-sm">
                  {p.checks.map((c) => (
                    <li key={c.text}>
                      {c.text}{" "}
                      {c.to && (
                        <Link to={c.to} className="font-medium whitespace-nowrap text-accent hover:underline">
                          {t("phases.open")}
                        </Link>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-sm text-muted italic">{t("phases.nothing")}</p>
              )}
            </Card>
          </li>
        ))}
      </ol>
    </>
  );
}
