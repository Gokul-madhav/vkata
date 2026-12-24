import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { getAnalytics, type AnalyticsSummary, type GroupStats } from "../../api/analytics";
import { filterQuery } from "../../api/calls";
import { useAuth } from "../../auth/AuthProvider";
import { BarList, Card, ChartCard, ErrorState, LoadingBlock, PageHeader, SegmentedControl, StatTile, TrendChart } from "../../components/kit";
import { formatPeriod } from "../../lib/analyticsView";
import { useCallFilters } from "../../lib/callFilters";
import { pct, seconds } from "../../lib/format";
import { useValueLabel } from "../../lib/labels";
import { CallFilters } from "../calls/CallFilters";

const INTENT_ORDER = ["high", "medium", "low", "unknown"];
const SENTIMENT_ORDER = ["positive", "neutral", "mixed", "negative"];

function useOrdered() {
  const label = useValueLabel();
  return (dist: Record<string, number>, order?: string[]) => {
    const keys = order
      ? [...order.filter((k) => k in dist), ...Object.keys(dist).filter((k) => !order.includes(k))]
      : Object.keys(dist).sort((a, b) => (dist[b] ?? 0) - (dist[a] ?? 0));
    return keys.map((k) => ({ key: k, label: label(k), value: dist[k] ?? 0 }));
  };
}

export function KpiRow({ a }: { a: AnalyticsSummary }) {
  const { t } = useTranslation();
  const x = a.totals;
  const perCall = a.cost.per_call ? Number(a.cost.per_call) : null;
  const digits = perCall !== null && perCall < 1 ? 4 : 2;
  const onlyInr = a.cost.currencies.length === 1 && a.cost.currencies[0] === "INR";
  const cost = perCall === null ? "—" : onlyInr ? `₹${perCall.toFixed(digits)}` : `${perCall.toFixed(digits)} ${a.cost.currencies.join("/")}`.trim();
  const admin = Boolean(useAuth().me?.platform_admin);
  const sec = (ms: number | null) => (ms !== null ? `${(ms / 1000).toFixed(2)} s` : "—");
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <StatTile label={t("analytics.calls")} value={x.calls} note={t("analytics.dialled", { count: x.dialled })} />
      <StatTile label={t("overview.answerRate")} value={pct(x.answer_rate)} note={t("analytics.answered", { count: x.answered })} />
      <StatTile label={t("analytics.completed")} value={x.successful} note={t("analytics.failedLine", { failed: x.failed, noAnswer: x.no_answer, busy: x.busy })} />
      <StatTile label={t("overview.avgTalk")} value={seconds(x.avg_duration_s)} />
      <StatTile label={t("overview.minutes")} value={x.total_minutes} note={t("analytics.billed")} />
      <StatTile label={t("analytics.latency")} value={sec(a.latency.p50_ms)} note={admin ? t("analytics.latencyNote", { p95: sec(a.latency.p95_ms), turns: a.latency.turns }) : t("analytics.latencyPlain")} />
      <StatTile label={t("analytics.costPerCall")} value={cost} note={t("analytics.withCost", { count: a.cost.calls_with_cost })} />
      <StatTile label={t("analytics.satisfaction")} value={a.satisfaction.average ?? "—"} note={t("analytics.estimate", { count: a.satisfaction.calls })} />
    </div>
  );
}

function GroupTable({ title, rows, linkBase, filterKey }: { title: string; rows: GroupStats[]; linkBase: string; filterKey: string }) {
  const { t } = useTranslation();
  return (
    <Card title={title} bodyClassName="p-0">
      {rows.length === 0 ? (
        <p className="p-5 text-sm text-muted">{t("analytics.noCalls")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">{title}</caption>
            <thead className="bg-surface-2 text-left text-xs text-muted">
              <tr>
                <th scope="col" className="px-3 py-2.5 font-medium">{t("analytics.name")}</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">{t("analytics.calls")}</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">{t("overview.answerRate")}</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">{t("analytics.completed")}</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium" title={t("analytics.positiveHint")}>{t("analytics.positive")}</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">{t("overview.avgTalk")}</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {rows.map((g) => (
                <tr key={g.id ?? "none"} className="border-t border-line">
                  <td className="px-3 py-2.5">
                    {g.id ? (
                      <>
                        <Link to={`/calls${filterQuery({ [filterKey]: g.id })}`} className="hover:underline" title={t("analytics.openCalls")}>
                          {g.name}
                        </Link>
                        <Link to={`${linkBase}/${g.id}`} className="ml-2 text-xs text-muted hover:underline">
                          {t("analytics.open")}
                        </Link>
                      </>
                    ) : (
                      g.name
                    )}
                  </td>
                  <td className="px-3 text-right">{g.calls}</td>
                  <td className="px-3 text-right">{pct(g.answer_rate)}</td>
                  <td className="px-3 text-right">{g.successful}</td>
                  <td className="px-3 text-right">{g.positive}</td>
                  <td className="px-3 text-right">{seconds(g.avg_duration_s)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

export function AnalyticsPage() {
  const { t } = useTranslation();
  const ordered = useOrdered();
  const [filters] = useCallFilters();
  const [bucket, setBucket] = useState<"day" | "week" | "month">("day");
  const q = useQuery({
    queryKey: ["analytics", filters, bucket],
    queryFn: () => getAnalytics({ ...filters, bucket }),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader title={t("analytics.title")} subtitle={t("analytics.subtitle")} />
      <div className="flex flex-col gap-6">
        <Card>
          <CallFilters />
        </Card>
        {q.isPending ? (
          <LoadingBlock rows={4} />
        ) : q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : (
          <>
            <KpiRow a={q.data} />
            <ChartCard
              title={t("analytics.overTime")}
              action={
                <SegmentedControl
                  label={t("analytics.groupBy")}
                  value={bucket}
                  onChange={setBucket}
                  options={(["day", "week", "month"] as const).map((b) => ({ value: b, label: t(`analytics.${b}`) }))}
                />
              }
            >
              <TrendChart
                points={q.data.trend.points}
                series={[
                  { key: "calls", label: t("analytics.calls"), color: 1 },
                  { key: "answered", label: t("analytics.answeredSeries"), color: 2 },
                ]}
                xKey="period"
                formatX={formatPeriod(q.data.trend.bucket)}
              />
            </ChartCard>
            <div className="grid gap-5 lg:grid-cols-2">
              <ChartCard title={t("analytics.outcomes")}>
                <BarList items={ordered(q.data.outcomes)} empty={t("analytics.noAnalysed")} />
              </ChartCard>
              <ChartCard title={t("analytics.intent")}>
                <BarList items={ordered(q.data.intent, INTENT_ORDER)} empty={t("analytics.noAnalysed")} />
              </ChartCard>
              <ChartCard title={t("analytics.sentiment")}>
                <BarList items={ordered(q.data.sentiment, SENTIMENT_ORDER)} empty={t("analytics.noAnalysed")} />
              </ChartCard>
              <ChartCard title={t("analytics.satisfactionRange")}>
                <BarList
                  items={q.data.satisfaction.buckets.map((b) => ({ key: String(b.from), label: `${b.from}–${b.to}`, value: b.calls }))}
                  empty={t("analytics.noSatisfaction")}
                />
              </ChartCard>
            </div>
            <div className="grid gap-5 xl:grid-cols-2">
              <GroupTable title={t("nav.campaigns")} rows={q.data.by_campaign} linkBase="/campaigns" filterKey="campaign_id" />
              <GroupTable title={t("nav.yourAgents")} rows={q.data.by_agent} linkBase="/agents" filterKey="agent_id" />
            </div>
            <p className="text-xs text-muted">{t("analytics.footnote", { tz: q.data.filters.timezone })}</p>
          </>
        )}
      </div>
    </>
  );
}
