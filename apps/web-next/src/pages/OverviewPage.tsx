import { useQuery } from "@tanstack/react-query";
import { NextStep } from "./home/NextStep";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { listAgents } from "../api/agents";
import { getAnalytics } from "../api/analytics";
import { atLeast } from "../api/auth";
import { useAuth } from "../auth/AuthProvider";
import { humanize } from "../api/calls";
import { Card, EmptyState, ErrorState, LoadingBlock, PageHeader, StatTile, StatusPill } from "../components/kit";
import { pct, seconds } from "../lib/format";
import { outcomeTone } from "../lib/status";
import { markTourSeen, tourSeen, usePageTour, type TourStep } from "../app/tour";
import { AgentBuilderHero } from "./home/AgentBuilderHero";
import { Welcome } from "./home/Welcome";

function isoDay(d: Date): string {
  return d.toLocaleDateString("en-CA"); // YYYY-MM-DD in local time
}

/** Last 30 days at a glance, from GET /analytics/summary (real records only). */
export function OverviewPage() {
  const { t } = useTranslation();
  const from = new Date();
  from.setDate(from.getDate() - 29);
  const range = { date_from: isoDay(from), date_to: isoDay(new Date()) };
  const q = useQuery({ queryKey: ["analytics", "overview", range], queryFn: () => getAnalytics(range) });
  const { org } = useAuth();
  const canBuild = org ? atLeast(org.role, "manager") : false;
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents, enabled: canBuild });
  const first = agents.data?.items.length === 0;
  const [params, setParams] = useSearchParams();
  const focusBuilder = useCallback(() => setParams({ build: "1" }, { replace: true }), [setParams]);

  const steps = useMemo<TourStep[]>(() => {
    const s = (key: string, target?: string): TourStep => ({ target, title: t(`tour.home.${key}.title`), body: t(`tour.home.${key}.body`) });
    const list = [
      ...(canBuild ? [s("describe", "hero"), s("modes", "modes")] : [s("welcome")]),
      s("agents", "nav-agents"),
      s("minutes", "credits"),
      s("number", "nav-numbers"),
      s("calling", "nav-calling"),
      s("results", "nav-results"),
    ];
    if (canBuild) list.push({ ...s("ready", "hero"), finish: { label: t("tour.home.ready.cta"), run: focusBuilder } });
    return list;
  }, [t, canBuild, focusBuilder]);
  const startTour = usePageTour("home", steps);

  // "Take the tour" from another page lands here with ?tour=1.
  const wantsTour = params.get("tour") === "1";
  useEffect(() => {
    if (!wantsTour) return;
    setParams({}, { replace: true });
    const timer = window.setTimeout(startTour, 300);
    return () => window.clearTimeout(timer);
  }, [wantsTour, setParams, startTour]);

  const [welcome, setWelcome] = useState(() => !tourSeen("welcome"));
  const closeWelcome = useCallback(() => {
    markTourSeen("welcome");
    setWelcome(false);
  }, []);

  return (
    <div className="mx-auto max-w-5xl">
      {canBuild && first && welcome && (
        <Welcome
          onGuide={() => {
            closeWelcome();
            window.setTimeout(startTour, 250);
          }}
          onSkip={() => {
            closeWelcome();
            focusBuilder();
          }}
        />
      )}
      {canBuild && !first && agents.data && <NextStep />}
      {canBuild && <AgentBuilderHero first={first} />}
      <PageHeader title={t("overview.title")} subtitle={t("overview.subtitle")} />
      {q.isPending ? (
        <LoadingBlock rows={4} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.totals.calls === 0 ? (
        <EmptyState title={t("overview.emptyTitle")} body={t("overview.emptyBody")} />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <StatTile label={t("overview.calls")} value={q.data.totals.calls.toLocaleString()} />
            <StatTile label={t("overview.answerRate")} value={pct(q.data.totals.answer_rate)} />
            <StatTile label={t("overview.avgTalk")} value={seconds(q.data.totals.avg_duration_s)} />
            <StatTile label={t("overview.minutes")} value={(Math.round(q.data.totals.total_minutes * 10) / 10).toLocaleString()} />
            <StatTile
              label={t("overview.followupsDue")}
              value={q.data.followups.due_today}
              note={
                q.data.followups.overdue > 0 ? (
                  <StatusPill tone="warn">{t("overview.overdue", { count: q.data.followups.overdue })}</StatusPill>
                ) : undefined
              }
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-[1fr_1.4fr]">
            <Card title={t("overview.outcomes")}>
              {Object.keys(q.data.outcomes).length === 0 ? (
                <p className="text-sm text-muted">{t("overview.noOutcomes")}</p>
              ) : (
                <ul className="space-y-2.5">
                  {Object.entries(q.data.outcomes)
                    .sort((a, b) => b[1] - a[1])
                    .map(([k, n]) => (
                      <li key={k} className="flex items-center justify-between gap-3">
                        <StatusPill tone={outcomeTone(k)}>{humanize(k)}</StatusPill>
                        <span className="text-sm font-semibold">{n}</span>
                      </li>
                    ))}
                </ul>
              )}
            </Card>

            <Card title={t("overview.campaigns")} bodyClassName="p-0">
              {q.data.by_campaign.length === 0 ? (
                <p className="p-5 text-sm text-muted">{t("overview.noCampaigns")}</p>
              ) : (
                <table className="w-full text-sm">
                  <thead className="bg-surface-2 text-left text-xs text-muted">
                    <tr>
                      <th className="px-5 py-2 font-medium">{t("overview.campaign")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.calls")}</th>
                      <th className="px-3 py-2 text-right font-medium">{t("overview.answered")}</th>
                      <th className="px-5 py-2 text-right font-medium">{t("overview.successful")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {q.data.by_campaign.map((c) => (
                      <tr key={c.id ?? c.name} className="h-11 border-t border-line">
                        <td className="px-5">{c.name}</td>
                        <td className="px-3 text-right">{c.calls}</td>
                        <td className="px-3 text-right">{pct(c.answer_rate)}</td>
                        <td className="px-5 text-right">{c.successful}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
