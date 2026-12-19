import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { ArrowRight, Bot, FlaskConical, PhoneIncoming, PhoneOutgoing } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { AgentSummary } from "../../api/agents";
import type { AnalyticsSummary } from "../../api/analytics";
import { listCalls } from "../../api/calls";
import { listCampaigns, type CampaignStatus, type CampaignSummary } from "../../api/campaigns";
import { listFollowUps } from "../../api/followups";
import { BarList, buttonClass, Card, ErrorState, Skeleton, StatusPill, TrendChart, type Tone } from "../../components/kit";
import { formatPeriod } from "../../lib/analyticsView";
import { dateTime, pct, seconds } from "../../lib/format";
import { callStatusTone, useValueLabel } from "../../lib/labels";
import { outcomeTone } from "../../lib/status";

function More({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="inline-flex shrink-0 items-center gap-1 text-[13px] font-medium text-accent hover:underline">
      {children}
      <ArrowRight className="size-3.5" aria-hidden />
    </Link>
  );
}

/** A card whose body waits for its own data: one slow or failed list never hides the others. */
function Panel<T>({ title, more, q, children }: { title: ReactNode; more: ReactNode; q: UseQueryResult<T>; children: (data: T) => ReactNode }) {
  return (
    <Card title={title} action={more} className="overflow-hidden" bodyClassName="p-0">
      {q.isPending ? (
        <div className="space-y-3 p-5">
          <Skeleton className="h-9" />
          <Skeleton className="h-9" />
        </div>
      ) : q.isError ? (
        <div className="p-4">
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        </div>
      ) : (
        children(q.data)
      )}
    </Card>
  );
}

function Nothing({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 px-5 py-6 text-sm text-muted">
      <p>{text}</p>
      {children}
    </div>
  );
}

const ROW = "flex items-center gap-3 px-5 py-3 transition-colors hover:bg-surface-2 focus-visible:-outline-offset-2";

/** Last 30 days: four numbers beside the day-by-day chart. */
export function Numbers({ a }: { a: AnalyticsSummary }) {
  const { t } = useTranslation();
  const x = a.totals;
  const cells = [
    { label: t("overview.calls"), value: x.calls.toLocaleString() },
    { label: t("overview.answerRate"), value: pct(x.answer_rate), note: t("analytics.answered", { count: x.answered }) },
    { label: t("overview.avgTalk"), value: seconds(x.avg_duration_s) },
    { label: t("overview.minutes"), value: (Math.round(x.total_minutes * 10) / 10).toLocaleString() },
  ];
  return (
    <Card title={t("home.numbers")} action={<More to="/analytics">{t("home.allAnalytics")}</More>} className="overflow-hidden" bodyClassName="p-0">
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <dl className="grid grid-cols-2 gap-px border-line bg-line max-lg:border-b lg:border-r">
          {cells.map((c) => (
            <div key={c.label} className="flex flex-col justify-center bg-surface px-5 py-4">
              <dt className="text-[13px] text-muted">{c.label}</dt>
              <dd className="mt-1 text-[28px] leading-tight font-semibold tracking-tight">{c.value}</dd>
              {c.note && <dd className="text-xs text-muted">{c.note}</dd>}
            </div>
          ))}
        </dl>
        <div className="p-5">
          <TrendChart
            points={a.trend.points}
            series={[
              { key: "calls", label: t("analytics.calls"), color: 1 },
              { key: "answered", label: t("analytics.answeredSeries"), color: 2 },
            ]}
            xKey="period"
            formatX={formatPeriod(a.trend.bucket)}
          />
        </div>
      </div>
    </Card>
  );
}

export function Results({ a }: { a: AnalyticsSummary }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const items = Object.entries(a.outcomes)
    .sort((p, q) => q[1] - p[1])
    .slice(0, 6)
    .map(([key, value]) => ({ key, label: label(key), value }));
  return (
    <Card title={t("home.results")}>
      <BarList items={items} empty={t("overview.noOutcomes")} />
    </Card>
  );
}

export function RecentCalls() {
  const { t } = useTranslation();
  const label = useValueLabel();
  const q = useQuery({ queryKey: ["calls", "home"], queryFn: () => listCalls({ page_size: 6 }) });
  return (
    <Panel title={t("home.recent")} more={<More to="/calls">{t("home.allCalls")}</More>} q={q}>
      {({ items }) =>
        items.length === 0 ? (
          <Nothing text={t("overview.emptyTitle")} />
        ) : (
          <ul className="divide-y divide-line">
            {items.map((c) => {
              const inbound = c.direction === "inbound";
              const Icon = inbound ? PhoneIncoming : PhoneOutgoing;
              return (
                <li key={c.id}>
                  <Link to={`/calls/${c.id}`} className={ROW}>
                    <span className="grid size-9 shrink-0 place-items-center rounded-full bg-surface-2 text-muted">
                      <Icon className="size-4" aria-hidden />
                      <span className="sr-only">{t(inbound ? "home.incoming" : "home.outgoing")}</span>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{c.contact_name ?? c.to_masked}</span>
                      <span className="block truncate text-[13px] text-muted">
                        {[c.agent_name, dateTime(c.queued_at), c.duration_s ? seconds(c.duration_s) : null].filter(Boolean).join(" · ")}
                      </span>
                    </span>
                    {c.analysis_outcome ? (
                      <StatusPill tone={outcomeTone(c.analysis_outcome)}>{label(c.analysis_outcome)}</StatusPill>
                    ) : (
                      <StatusPill tone={callStatusTone(c.status)}>{label(c.status)}</StatusPill>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        )
      }
    </Panel>
  );
}

export function FollowUps({ counts }: { counts: AnalyticsSummary["followups"] }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["followups", "home"], queryFn: () => listFollowUps({ status: "open" }) });
  return (
    <Panel title={t("followups.title")} more={<More to="/followups">{t("home.seeAll")}</More>} q={q}>
      {({ items }) =>
        items.length === 0 ? (
          <Nothing text={t("home.noFollowups")} />
        ) : (
          <>
            {counts.overdue + counts.due_today > 0 && (
              <div className="flex flex-wrap gap-2 border-b border-line px-5 py-3">
                {counts.overdue > 0 && (
                  <Link to="/followups?show=overdue">
                    <StatusPill tone="warn">{t("overview.overdue", { count: counts.overdue })}</StatusPill>
                  </Link>
                )}
                {counts.due_today > 0 && (
                  <Link to="/followups?show=today">
                    <StatusPill tone="neutral">{t("home.dueToday", { count: counts.due_today })}</StatusPill>
                  </Link>
                )}
              </div>
            )}
            <ul className="divide-y divide-line">
              {items.slice(0, 4).map((f) => (
                <li key={f.id}>
                  <Link to={f.call_id ? `/calls/${f.call_id}` : "/followups"} className={ROW}>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{f.contact_name ?? f.to_masked ?? t("followups.unknown")}</span>
                      <span className="block truncate text-[13px] text-muted">
                        {f.details || t(`followups.kinds.${f.kind}`, { defaultValue: f.kind })}
                      </span>
                    </span>
                    <span className="shrink-0 text-[13px] text-muted">{f.due_at ? dateTime(f.due_at) : t("followups.noDue")}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </>
        )
      }
    </Panel>
  );
}

const CAMPAIGN_TONE: Record<CampaignStatus, Tone> = {
  running: "ok",
  scheduled: "neutral",
  paused: "warn",
  stopping: "warn",
  stopped: "neutral",
  draft: "neutral",
  completed: "neutral",
};
const CAMPAIGN_ORDER: CampaignStatus[] = ["running", "stopping", "paused", "scheduled", "draft", "completed", "stopped"];

function CampaignRow({ c }: { c: CampaignSummary }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const { total, done, blocked, cancelled } = c.progress;
  const finished = done + blocked + cancelled;
  const share = total ? Math.round((finished / total) * 100) : 0;
  return (
    <Link to={`/campaigns/${c.id}`} className="block px-5 py-3 transition-colors hover:bg-surface-2 focus-visible:-outline-offset-2">
      <span className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{c.name}</span>
        <StatusPill tone={CAMPAIGN_TONE[c.status]}>{label(c.status)}</StatusPill>
      </span>
      <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <span className="block h-full rounded-full bg-accent" style={{ width: `${share}%` }} />
      </span>
      <span className="mt-1.5 block text-[13px] text-muted">{t("home.progress", { done: finished, total })}</span>
    </Link>
  );
}

export function Campaigns({ canBuild }: { canBuild: boolean }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["campaigns", "all"], queryFn: listCampaigns, staleTime: 60_000 });
  return (
    <Panel title={t("overview.campaigns")} more={<More to="/campaigns">{t("home.seeAll")}</More>} q={q}>
      {({ items }) =>
        items.length === 0 ? (
          <Nothing text={t("home.noCampaigns")}>
            {canBuild && (
              <Link to="/campaigns/new" className={buttonClass("secondary", "sm")}>
                {t("home.newCampaign")}
              </Link>
            )}
          </Nothing>
        ) : (
          <ul className="divide-y divide-line">
            {[...items]
              .sort((a, b) => CAMPAIGN_ORDER.indexOf(a.status) - CAMPAIGN_ORDER.indexOf(b.status))
              .slice(0, 3)
              .map((c) => (
                <li key={c.id}>
                  <CampaignRow c={c} />
                </li>
              ))}
          </ul>
        )
      }
    </Panel>
  );
}

export function Agents({ items, canBuild }: { items: AgentSummary[]; canBuild: boolean }) {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="home-agents">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 id="home-agents" className="text-lg font-semibold">
          {t("home.agents")}
        </h2>
        <More to="/agents">{t("home.allAgents", { count: items.length })}</More>
      </div>
      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.slice(0, 3).map((a) => (
          <li key={a.id} className="flex flex-col rounded-card border border-line bg-surface p-4 shadow-card">
            <div className="flex items-start gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-control bg-accent-soft text-accent">
                <Bot className="size-5" aria-hidden />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold">{a.name}</p>
                <p className="truncate text-[13px] text-muted">{a.languages.map((l) => t(`languages.${l}`)).join(", ")}</p>
              </div>
              <StatusPill tone={a.status === "published" ? "ok" : "neutral"}>{t(a.status === "published" ? "home.live" : "home.draft")}</StatusPill>
            </div>
            <div className="mt-4 flex gap-2">
              <Link to={`/agents/${a.id}`} className={buttonClass("secondary", "sm", "flex-1")} aria-label={t("home.openAgent", { name: a.name })}>
                {t("home.open")}
              </Link>
              {canBuild && (
                <Link to={`/agents/${a.id}/test`} className={buttonClass("secondary", "sm", "flex-1")} aria-label={t("home.testAgent", { name: a.name })}>
                  <FlaskConical className="size-3.5" aria-hidden />
                  {t("home.test")}
                </Link>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
