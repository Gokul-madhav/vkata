import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { getAnalytics, type GroupStats } from "../../api/analytics";
import { filterQuery, humanize } from "../../api/calls";
import { errorLines } from "../../api/client";
import { CallFilterBar } from "../../components/CallFilterBar";
import { useCallFilters } from "../../lib/callFilters";
import { BarList, TrendChart } from "../../components/charts";
import { KpiRow } from "../../components/KpiRow";
import { formatPeriod, ordered, TREND_SERIES } from "../../lib/analyticsView";
import { pct, seconds } from "../../lib/format";
import { ErrorAlert } from "../../components/ui/Alert";
import { Skeleton } from "../../components/ui/Card";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";

const INTENT_ORDER = ["high", "medium", "low", "unknown"];
const SENTIMENT_ORDER = ["positive", "neutral", "mixed", "negative"];

function GroupTable({ title, rows, linkBase, filterKey }: { title: string; rows: GroupStats[]; linkBase?: string; filterKey: string }) {
  return (
    <Panel title={title} flush>
      {rows.length === 0 ? (
        <EmptyState compact title="No calls." />
      ) : (
        <div className={table.wrap}>
        <table className={table.table}>
          <thead className={table.thead}>
            <tr>
              <th className={table.th}>Name</th>
              <th className={`${table.th} text-right`}>Calls</th>
              <th className={`${table.th} text-right`}>Answer rate</th>
              <th className={`${table.th} text-right`}>Completed</th>
              <th className={`${table.th} text-right`} title="Interested, callback requested or meeting scheduled">
                Positive
              </th>
              <th className={`${table.th} text-right`}>Avg talk</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((g) => (
              <tr key={g.id ?? "none"} className={table.tr}>
                <td className={table.td}>
                  {g.id ? (
                    <Link to={`/calls${filterQuery({ [filterKey]: g.id })}`} className="hover:underline" title="Open these calls">
                      {g.name}
                    </Link>
                  ) : (
                    g.name
                  )}
                  {g.id && linkBase && (
                    <Link to={`${linkBase}/${g.id}`} className="ml-2 text-xs text-muted hover:underline">
                      open
                    </Link>
                  )}
                </td>
                <td className={`${table.td} text-right tabular-nums`}>{g.calls}</td>
                <td className={`${table.td} text-right tabular-nums`}>{pct(g.answer_rate)}</td>
                <td className={`${table.td} text-right tabular-nums`}>{g.successful}</td>
                <td className={`${table.td} text-right tabular-nums`}>{g.positive}</td>
                <td className={`${table.td} text-right tabular-nums`}>{seconds(g.avg_duration_s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </Panel>
  );
}

export function AnalyticsPage() {
  const [filters] = useCallFilters();
  const [bucket, setBucket] = useState<"day" | "week" | "month">("day");
  const q = useQuery({
    queryKey: ["analytics", filters, bucket],
    queryFn: () => getAnalytics({ ...filters, bucket }),
    placeholderData: keepPreviousData,
  });
  return (
    <section aria-labelledby="analytics-title" className="flex flex-col gap-6">
      <PageHeader
        id="analytics-title"
        title="Analytics"
        description="Computed from stored calls only. Outcome, intent, sentiment and satisfaction are AI estimates (corrections win)."
      />
      <Panel title="Filters" icon="filter">
        <CallFilterBar />
      </Panel>
      {q.isPending ? (
        <div className="grid gap-3 md:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      ) : q.isError ? (
        <ErrorAlert lines={errorLines(q.error)} />
      ) : (
        <>
          <KpiRow a={q.data} />
          <Panel
            title="Calls over time"
            actions={
              <div className="flex rounded-lg bg-surface-2 p-0.5" role="radiogroup" aria-label="Group by">
                {(["day", "week", "month"] as const).map((b) => (
                  <button
                    key={b}
                    type="button"
                    role="radio"
                    aria-checked={bucket === b}
                    onClick={() => setBucket(b)}
                    className={`rounded-md px-3 py-1 text-xs font-medium transition ${bucket === b ? "bg-surface text-ink shadow-xs" : "text-muted hover:text-ink"}`}
                  >
                    {humanize(b)}
                  </button>
                ))}
              </div>
            }
          >
            <TrendChart points={q.data.trend.points} series={TREND_SERIES} xKey="period" formatX={formatPeriod(q.data.trend.bucket)} />
          </Panel>
          <div className="grid gap-5 lg:grid-cols-2">
            <Panel title="Outcomes">
              <div>
                <BarList items={ordered(q.data.outcomes)} empty="No analysed calls." />
              </div>
            </Panel>
            <Panel title="Buying intent">
              <div>
                <BarList items={ordered(q.data.intent, INTENT_ORDER)} empty="No analysed conversations." />
              </div>
            </Panel>
            <Panel title="Sentiment">
              <div>
                <BarList items={ordered(q.data.sentiment, SENTIMENT_ORDER)} empty="No analysed conversations." />
              </div>
            </Panel>
            <Panel title="Satisfaction (0–100)">
              <div>
                <BarList
                  items={q.data.satisfaction.buckets.map((b) => ({ key: String(b.from), label: `${b.from}–${b.to}`, value: b.calls }))}
                  empty="No satisfaction estimates."
                />
              </div>
            </Panel>
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <GroupTable title="Campaigns" rows={q.data.by_campaign} linkBase="/campaigns" filterKey="campaign_id" />
            <GroupTable title="Agents" rows={q.data.by_agent} linkBase="/agents" filterKey="agent_id" />
          </div>
          <p className="text-xs text-muted">
            Answer rate = answered ÷ dialled. Minutes are billed seconds ÷ 60. Latency is the time from the end of the caller's speech to the
            agent's first audio, opening turn excluded. Dates are in {q.data.filters.timezone}.
          </p>
        </>
      )}
    </section>
  );
}
