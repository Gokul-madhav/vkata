import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { atLeast } from "../../api/auth";
import { changePlan, getBilling, listPlans, refreshUsage, type Billing, type Meter } from "../../api/billing";
import { formatDateTime } from "../../api/calls";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { TrendChart } from "../../components/charts";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { PageHeader, Panel } from "../../components/ui/Page";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";

/** Phase 9: plan, limits and usage, all from stored records (calls and usage_records). */

const METRICS: Record<string, { label: string; help: string }> = {
  call_minutes: { label: "Call minutes", help: "Provider-billed time (talk time when the provider sent none)." },
  telephony_cost: { label: "Telephony cost", help: "What the telephony provider charged, as it reported it." },
  call_seconds: { label: "Conversation time", help: "Seconds the voice agent was on the line (measured by vkata)." },
  stt_audio_seconds: { label: "Speech-to-text", help: "Seconds of caller audio transcribed." },
  llm_input_tokens: { label: "Conversation AI: input tokens", help: "Prompt tokens during calls." },
  llm_output_tokens: { label: "Conversation AI: output tokens", help: "Reply tokens during calls." },
  llm_cache_read_tokens: { label: "Conversation AI: cached tokens", help: "Prompt tokens read from cache." },
  tts_characters: { label: "Voice (text-to-speech)", help: "Characters spoken by the agent." },
  analysis_input_tokens: { label: "Call analysis: input tokens", help: "Transcript sent for analysis." },
  analysis_output_tokens: { label: "Call analysis: output tokens", help: "Analysis written by the model." },
};

const UNITS: Record<string, string> = { seconds: "s", tokens: "tokens", characters: "chars", minutes: "min", currency: "" };

function fmt(n: number | string, digits = 0): string {
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function MeterTile({ label, m, unit = "" }: { label: string; m: Meter; unit?: string }) {
  const share = m.limit > 0 ? m.used / m.limit : 0;
  const full = share >= 1;
  return (
    <div className="rounded-xl border border-line bg-surface p-4 shadow-xs">
      <div className="flex items-center justify-between gap-2">
        <p className="truncate text-xs font-medium text-muted">{label}</p>
        {full ? <Badge tone="warn">Limit reached</Badge> : share >= 0.8 ? <Badge tone="warn">Almost full</Badge> : null}
      </div>
      <p className="mt-1 text-2xl font-semibold tabular-nums">
        {fmt(m.used, 1)}
        <span className="text-base font-normal text-muted">
          {" "}
          / {fmt(m.limit)} {unit}
        </span>
      </p>
      <div
        className="mt-2 h-2 rounded-full bg-surface-2"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={m.limit}
        aria-valuenow={m.used}
      >
        <div className="h-2 rounded-full bg-series-1" style={{ width: `${Math.min(100, Math.max(m.used > 0 ? 2 : 0, share * 100))}%` }} />
      </div>
    </div>
  );
}

function UsageTable({ b }: { b: Billing }) {
  if (b.usage.length === 0)
    return <p className="text-sm text-muted">No usage recorded this period yet{b.aggregated_at ? "" : " (totals are rebuilt every 10 minutes)"}.</p>;
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-muted">
        <tr>
          <th className="py-1.5 font-medium">What</th>
          <th className="py-1.5 text-right font-medium">This period</th>
          <th className="py-1.5 text-right font-medium">Calls</th>
        </tr>
      </thead>
      <tbody>
        {b.usage.map((u) => {
          const meta = METRICS[u.metric];
          return (
            <tr key={u.metric} className="border-t border-line">
              <td className="py-1.5">
                {meta?.label ?? u.metric}
                {meta && <span className="block text-xs text-muted">{meta.help}</span>}
              </td>
              <td className="py-1.5 text-right tabular-nums">
                {fmt(u.quantity, u.unit === "currency" ? 3 : 1)} {UNITS[u.unit] ?? u.unit}
              </td>
              <td className="py-1.5 text-right tabular-nums">{u.calls}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const DAY_SERIES = [{ key: "minutes", label: "Call minutes", stroke: "stroke-series-1", fill: "bg-series-1 fill-series-1" }];

export function BillingPage() {
  const { org } = useAuth();
  const isOwner = org ? atLeast(org.role, "owner") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const qc = useQueryClient();
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling });
  const plans = useQuery({ queryKey: ["billing-plans"], queryFn: listPlans });
  const refresh = useMutation({ mutationFn: refreshUsage, onSuccess: (b) => qc.setQueryData(["billing"], b) });
  const change = useMutation({ mutationFn: changePlan, onSuccess: () => void qc.invalidateQueries({ queryKey: ["billing"] }) });

  return (
    <section aria-labelledby="billing-title" className="flex flex-col gap-6">
      <PageHeader
        id="billing-title"
        title="Billing & usage"
        description="Your plan, its limits, and what was used this period. Counted only from stored call records."
        actions={
          isAdmin &&
          billing.data && (
            <Button onClick={() => refresh.mutate()} disabled={refresh.isPending}>
              {refresh.isPending ? "Refreshing…" : "Refresh usage now"}
            </Button>
          )
        }
      />
      {billing.isPending ? (
        <div className="grid gap-3 md:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      ) : billing.isError ? (
        <ErrorAlert lines={errorLines(billing.error)} />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent/30 bg-accent/5 px-5 py-4">
            <div>
              <p className="flex items-center gap-2 text-lg font-semibold">
                {billing.data.plan.name} plan
                <Badge tone={billing.data.status === "cancelled" || billing.data.status === "past_due" ? "bad" : "ok"}>{billing.data.status.replace("_", " ")}</Badge>
              </p>
              <p className="text-sm text-muted">
                Period {formatDateTime(billing.data.period_start)} – {formatDateTime(billing.data.period_end)} ·{" "}
                {Number(billing.data.plan.price_inr_month) === 0 ? "free" : `₹${fmt(billing.data.plan.price_inr_month)} / month`}
              </p>
            </div>
          </div>
          {billing.data.blocked_message && (
            <Alert tone="warn" title="Calls are paused by your plan">
              {billing.data.blocked_message} Running campaigns keep their place in the queue and continue when minutes are available.
            </Alert>
          )}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <MeterTile label="Call minutes this period" m={billing.data.minutes} unit="min" />
            <MeterTile label="Calls at the same time (now)" m={billing.data.concurrent_calls} />
            <MeterTile label="Agents" m={billing.data.agents} />
            <MeterTile label="Seats (members + pending invites)" m={billing.data.seats} />
          </div>
          <div className="grid gap-5 lg:grid-cols-5">
            <Panel title="Call minutes per day" className="lg:col-span-3">
              <TrendChart
                points={billing.data.daily_minutes}
                series={DAY_SERIES}
                xKey="day"
                formatX={(d) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })}
              />
            </Panel>
            <Panel title="Usage this period" className="lg:col-span-2">
              <UsageTable b={billing.data} />
              <p className="mt-3 text-xs text-muted">
                {billing.data.aggregated_at ? `Totals updated ${formatDateTime(billing.data.aggregated_at)}.` : "Totals not built yet."} Days are UTC.
                The minutes limit uses live call records.
              </p>
            </Panel>
          </div>
          <Panel title="Plans">
            <div className="grid gap-4 md:grid-cols-3">
              {(plans.data ?? []).map((p) => {
                const current = p.code === billing.data.plan.code;
                return (
                  <div key={p.code} className={`flex flex-col rounded-xl border p-4 ${current ? "border-accent bg-accent/5 ring-1 ring-accent" : "border-line"}`}>
                    <p className="font-semibold">{p.name}</p>
                    <p className="text-sm text-muted">{Number(p.price_inr_month) === 0 ? "Free" : `₹${fmt(p.price_inr_month)} / month`}</p>
                    <ul className="mt-3 flex flex-1 flex-col gap-1 text-sm">
                      <li>{fmt(p.minutes_per_month)} call minutes {Number(p.price_inr_month) === 0 ? "(one time)" : "/ month"}</li>
                      <li>{p.max_concurrent_calls} calls at the same time</li>
                      <li>{p.max_agents} agents</li>
                      <li>{p.max_seats} seats</li>
                    </ul>
                    {current ? (
                      <p className="mt-3 text-xs font-medium text-accent">Current plan</p>
                    ) : isOwner && billing.data.self_serve ? (
                      <Button className="mt-4" onClick={() => change.mutate(p.code)} disabled={change.isPending}>
                        Switch to {p.name}
                      </Button>
                    ) : null}
                  </div>
                );
              })}
            </div>
            <ErrorAlert lines={change.isError ? errorLines(change.error) : []} />
            <p className="mt-3 text-xs text-muted">
              Billing provider: {billing.data.provider}. Nothing is charged yet and there are no invoices; online payment (Razorpay) comes after
              approval.{!isOwner && " Only the owner can change the plan."}
            </p>
          </Panel>
        </>
      )}
    </section>
  );
}
