import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { getAnalytics } from "../api/analytics";
import { atLeast } from "../api/auth";
import { listCampaigns } from "../api/campaigns";
import { errorLines } from "../api/client";
import { PHASES, PHASE_STATUS_LABELS } from "../app/phases";
import { useAuth } from "../auth/AuthProvider";
import { BarList, StatTile, TrendChart } from "../components/charts";
import { KpiRow } from "../components/KpiRow";
import { ErrorAlert } from "../components/ui/Alert";
import { Badge } from "../components/ui/Badge";
import { LinkButton } from "../components/ui/Button";
import { Skeleton } from "../components/ui/Card";
import { Icon, type IconName } from "../components/ui/Icon";
import { EmptyState, PageHeader, Panel } from "../components/ui/Page";
import { formatPeriod, ordered, TREND_SERIES } from "../lib/analyticsView";
import { ProgressBar, StatusBadge } from "./campaigns/parts";

const ROLE_NOTE: Record<string, string> = {
  owner: "You can manage everything, including billing and other owners.",
  admin: "You can manage the team, settings and every workspace feature.",
  manager: "You can build agents and run campaigns.",
  agent: "You can work on contacts, calls and follow-ups.",
  viewer: "You can view agents, campaigns, calls and reports.",
};

const AREAS: { to: string; title: string; body: string; icon: IconName }[] = [
  { to: "/agents", title: "AI agents", body: "Build, publish and test voice agents.", icon: "bot" },
  { to: "/knowledge", title: "Knowledge base", body: "Documents and FAQs your agents answer from.", icon: "book" },
  { to: "/contacts", title: "Contacts", body: "People to call, their consent and opt-outs.", icon: "users" },
  { to: "/campaigns", title: "Campaigns", body: "Call a group of contacts within allowed hours.", icon: "megaphone" },
  { to: "/calls", title: "Calls", body: "Test calls, call history, transcripts, recordings.", icon: "phone" },
  { to: "/settings/compliance", title: "Compliance", body: "KYC, A2P, DLT, calling numbers, do-not-call list.", icon: "shield" },
];

function isoDay(d: Date): string {
  return d.toLocaleDateString("en-CA"); // YYYY-MM-DD in local time
}

/** Phase 8: the last 30 days at a glance, all from stored records. */
function Overview() {
  const from = new Date();
  from.setDate(from.getDate() - 29);
  const range = { date_from: isoDay(from), date_to: isoDay(new Date()) };
  const a = useQuery({ queryKey: ["analytics", "overview", range], queryFn: () => getAnalytics(range) });
  const campaigns = useQuery({ queryKey: ["campaigns", "all"], queryFn: listCampaigns });
  const active = (campaigns.data?.items ?? []).filter((c) =>
    ["running", "scheduled", "paused", "stopping"].includes(c.status),
  );
  if (a.isPending)
    return (
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  if (a.isError) return <ErrorAlert lines={errorLines(a.error)} />;
  const f = a.data.followups;
  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-baseline justify-between">
        <h2 className="text-base font-semibold">Last 30 days</h2>
        <Link to="/analytics" className="text-sm font-medium text-accent hover:underline">
          All analytics →
        </Link>
      </div>
      <KpiRow a={a.data} />
      <div className="grid gap-5 lg:grid-cols-3">
        <Panel title="Calls per day" className="lg:col-span-2">
          <TrendChart points={a.data.trend.points} series={TREND_SERIES} xKey="period" formatX={formatPeriod("day")} />
        </Panel>
        <Panel title="Outcomes">
          <BarList items={ordered(a.data.outcomes)} empty="No analysed calls yet." />
        </Panel>
      </div>
      <div className="grid gap-5 lg:grid-cols-3">
        <Panel
          title="Follow-ups"
          actions={
            <Link to="/followups" className="text-sm font-medium text-accent hover:underline">
              Open list →
            </Link>
          }
        >
          <div className="grid grid-cols-2 gap-3">
            <StatTile label="Follow-ups open" value={f.open} hint={`${f.unassigned} unassigned`} />
            <StatTile label="Overdue" value={f.overdue} hint={`${f.due_today} due today`} />
          </div>
        </Panel>
        <Panel
          title="Active campaigns"
          className="lg:col-span-2"
          flush
          actions={
            <Link to="/campaigns" className="text-sm font-medium text-accent hover:underline">
              All campaigns →
            </Link>
          }
        >
          {active.length === 0 ? (
            <EmptyState compact title="No campaign is running." />
          ) : (
            <ul className="divide-y divide-line">
              {active.map((c) => (
                <li key={c.id} className="grid items-center gap-3 px-5 py-3 sm:grid-cols-[1fr_auto_14rem]">
                  <Link to={`/campaigns/${c.id}`} className="truncate font-medium hover:underline">
                    {c.name}
                  </Link>
                  <span className="justify-self-start">
                    <StatusBadge status={c.status} />
                  </span>
                  {c.progress.total > 0 ? <ProgressBar progress={c.progress} /> : <span />}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

/** Home: the overview dashboard, then build progress and shortcuts. */
export function HomePage() {
  const { me, org } = useAuth();
  if (!me || !org) return null;
  const firstName = me.user.full_name.split(" ")[0];
  const done = PHASES.filter((p) => p.status === "done").length;
  const next = PHASES.find((p) => p.status !== "done");
  const canEdit = atLeast(org.role, "manager");
  return (
    <section aria-labelledby="home-title" className="flex flex-col gap-8">
      <PageHeader
        id="home-title"
        title={`Welcome, ${firstName}`}
        meta={
          <span className="inline-flex flex-wrap items-center gap-2">
            <strong className="font-medium text-ink">{org.organization_name}</strong>
            <Badge tone="neutral">{org.role}</Badge>
            <span>{ROLE_NOTE[org.role]}</span>
          </span>
        }
        actions={
          canEdit && (
            <>
              <LinkButton to="/agents/new">
                <Icon name="bot" />
                New agent
              </LinkButton>
              <LinkButton to="/campaigns/new" variant="primary">
                <Icon name="plus" />
                New campaign
              </LinkButton>
            </>
          )
        }
      />

      <Overview />

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <h2 className="mb-3 text-base font-semibold">Go to</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {AREAS.map((l) => (
              <Link
                key={l.to}
                to={l.to}
                className="group flex items-start gap-3 rounded-xl border border-line bg-surface p-4 shadow-xs transition hover:border-accent/60 focus-visible:outline-2 focus-visible:outline-accent"
              >
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                  <Icon name={l.icon} className="size-[18px]" />
                </span>
                <span className="min-w-0">
                  <span className="block font-medium group-hover:text-accent">{l.title}</span>
                  <span className="mt-0.5 block text-sm text-muted">{l.body}</span>
                </span>
              </Link>
            ))}
          </div>
        </div>

        <div>
          <h2 className="mb-3 text-base font-semibold">Build progress</h2>
          <Link
            to="/phases"
            className="block rounded-xl border border-line bg-surface p-5 shadow-xs transition hover:border-accent/60 focus-visible:outline-2 focus-visible:outline-accent"
          >
            <p className="text-3xl font-semibold tracking-tight tabular-nums">
              {done}
              <span className="text-base font-normal text-muted"> / {PHASES.length} phases done</span>
            </p>
            <div className="mt-3 flex gap-1" aria-hidden>
              {PHASES.map((p) => (
                <span
                  key={p.id}
                  title={p.name}
                  className={`h-2 flex-1 rounded-full ${
                    p.status === "done" ? "bg-ok" : p.status === "planned" ? "bg-surface-2" : "bg-warn"
                  }`}
                />
              ))}
            </div>
            {next && (
              <p className="mt-3 text-sm text-muted">
                Next: <strong className="font-medium text-ink">{next.name}</strong> (
                {PHASE_STATUS_LABELS[next.status].toLowerCase()})
              </p>
            )}
            <p className="mt-3 text-sm font-medium text-accent">Test by phase →</p>
          </Link>
        </div>
      </div>
    </section>
  );
}
