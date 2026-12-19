import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";

import { atLeast } from "../../api/auth";
import { changePlan, getBilling, listPlans, refreshUsage, type Billing, type Meter } from "../../api/billing";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, ChartCard, ErrorState, LoadingBlock, Notice, PageHeader, StatusPill, TrendChart, cn } from "../../components/kit";
import { dateTime } from "../../lib/format";
import { useValueLabel } from "../../lib/labels";
import { AddonCard } from "./AddonCard";
import { BuyCredits } from "./BuyCredits";

const UNITS: Record<string, string> = { seconds: "s", tokens: "tokens", characters: "chars", minutes: "min", currency: "" };

function fmt(n: number | string, digits = 0): string {
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function MeterTile({ label, m, unit = "" }: { label: string; m: Meter; unit?: string }) {
  const { t } = useTranslation();
  const share = m.limit > 0 ? m.used / m.limit : 0;
  return (
    <div className="rounded-card border border-line bg-surface p-4 shadow-card">
      <div className="flex items-center justify-between gap-2">
        <p className="truncate text-xs font-medium text-muted">{label}</p>
        {share >= 1 ? <StatusPill tone="bad">{t("billing.limitReached")}</StatusPill> : share >= 0.8 ? <StatusPill tone="warn">{t("billing.almostFull")}</StatusPill> : null}
      </div>
      <p className="mt-1 text-2xl font-semibold tabular-nums">
        {fmt(m.used, 1)}
        <span className="text-base font-normal text-muted">
          {" "}
          / {fmt(m.limit)} {unit}
        </span>
      </p>
      <div className="mt-2 h-2 rounded-full bg-surface-2" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={m.limit} aria-valuenow={m.used}>
        <div className="h-2 rounded-full bg-series-1" style={{ width: `${Math.min(100, Math.max(m.used > 0 ? 2 : 0, share * 100))}%` }} />
      </div>
    </div>
  );
}

function UsageTable({ b }: { b: Billing }) {
  const { t } = useTranslation();
  if (b.usage.length === 0) return <p className="text-sm text-muted">{b.aggregated_at ? t("billing.noUsage") : t("billing.noUsageYet")}</p>;
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">{t("billing.usage")}</caption>
      <thead className="text-left text-xs text-muted">
        <tr>
          <th className="py-1.5 font-medium">{t("billing.what")}</th>
          <th className="py-1.5 text-right font-medium">{t("billing.thisPeriod")}</th>
          <th className="py-1.5 text-right font-medium">{t("analytics.calls")}</th>
        </tr>
      </thead>
      <tbody>
        {b.usage.map((u) => (
          <tr key={u.metric} className="border-t border-line">
            <td className="py-1.5">
              {t(`billing.metrics.${u.metric}.label`, { defaultValue: u.metric })}
              <span className="block text-xs text-muted">{t(`billing.metrics.${u.metric}.help`, { defaultValue: "" })}</span>
            </td>
            <td className="py-1.5 text-right tabular-nums">
              {fmt(u.quantity, u.unit === "currency" ? 3 : 1)} {UNITS[u.unit] ?? u.unit}
            </td>
            <td className="py-1.5 text-right tabular-nums">{u.calls}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function BillingPage() {
  const { t } = useTranslation();
  const label = useValueLabel();
  const { org } = useAuth();
  const isOwner = org ? atLeast(org.role, "owner") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const qc = useQueryClient();
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling });
  const plans = useQuery({ queryKey: ["billing-plans"], queryFn: listPlans });
  const refresh = useMutation({ mutationFn: refreshUsage, onSuccess: (b) => qc.setQueryData(["billing"], b) });
  const change = useMutation({ mutationFn: changePlan, onSuccess: () => void qc.invalidateQueries({ queryKey: ["billing"] }) });
  const price = (p: string) => (Number(p) === 0 ? t("billing.free") : t("billing.perMonth", { price: fmt(p) }));

  return (
    <>
      <PageHeader
        title={t("billing.title")}
        subtitle={t("billing.subtitle")}
        actions={
          isAdmin &&
          billing.data && (
            <Button variant="secondary" icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => refresh.mutate()} disabled={refresh.isPending}>
              {refresh.isPending ? t("billing.refreshing") : t("billing.refresh")}
            </Button>
          )
        }
      />
      {billing.isPending ? (
        <LoadingBlock rows={4} />
      ) : billing.isError ? (
        <ErrorState error={billing.error} onRetry={() => void billing.refetch()} />
      ) : (
        <div className="flex flex-col gap-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-accent bg-accent-soft px-5 py-4">
            <div>
              <p className="flex items-center gap-2 text-lg font-semibold">
                {t("billing.plan", { name: billing.data.plan.name })}
                <StatusPill tone={billing.data.status === "cancelled" || billing.data.status === "past_due" ? "bad" : "ok"}>{label(billing.data.status)}</StatusPill>
              </p>
              <p className="text-sm text-muted">
                {t("billing.period", { from: dateTime(billing.data.period_start), to: dateTime(billing.data.period_end) })} · {price(billing.data.plan.price_inr_month)}
              </p>
            </div>
          </div>
          {billing.data.blocked_message && <Notice tone="warn" title={t("billing.paused")} lines={[billing.data.blocked_message, t("billing.pausedNote")]} />}
          <Notice tone="bad" lines={refresh.isError ? errorLines(refresh.error) : []} />
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <MeterTile label={t("billing.minutes")} m={billing.data.minutes} unit="min" />
            <MeterTile label={t("billing.concurrent")} m={billing.data.concurrent_calls} />
            <MeterTile label={t("billing.agents")} m={billing.data.agents} />
            <MeterTile label={t("billing.seats")} m={billing.data.seats} />
          </div>
          <AddonCard code="inbound" canBuy={isAdmin} />
          <BuyCredits canBuy={isAdmin} />
          <div className="grid gap-5 lg:grid-cols-5">
            <ChartCard title={t("billing.perDay")} className="lg:col-span-3">
              <TrendChart
                points={billing.data.daily_minutes}
                series={[{ key: "minutes", label: t("billing.callMinutes"), color: 1 }]}
                xKey="day"
                formatX={(d) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })}
              />
            </ChartCard>
            <Card title={t("billing.usage")} className="lg:col-span-2">
              <UsageTable b={billing.data} />
              <p className="mt-3 text-xs text-muted">
                {billing.data.aggregated_at ? t("billing.updated", { at: dateTime(billing.data.aggregated_at) }) : t("billing.notBuilt")} {t("billing.utc")}
              </p>
            </Card>
          </div>
          <Card title={t("billing.plans")}>
            <div className="grid gap-4 md:grid-cols-3">
              {(plans.data ?? []).map((p) => {
                const current = p.code === billing.data.plan.code;
                return (
                  <div key={p.code} className={cn("flex flex-col rounded-card border p-4", current ? "border-accent bg-accent-soft ring-1 ring-accent" : "border-line")}>
                    <p className="font-semibold">{p.name}</p>
                    <p className="text-sm text-muted">{price(p.price_inr_month)}</p>
                    <ul className="mt-3 flex flex-1 flex-col gap-1 text-sm">
                      <li>{t("billing.planMinutes", { n: fmt(p.minutes_per_month) })}</li>
                      <li>{t("billing.planConcurrent", { n: p.max_concurrent_calls })}</li>
                      <li>{t("billing.planAgents", { n: p.max_agents })}</li>
                      <li>{t("billing.planSeats", { n: p.max_seats })}</li>
                    </ul>
                    {current ? (
                      <p className="mt-3 text-xs font-medium">{t("billing.current")}</p>
                    ) : isOwner && billing.data.self_serve ? (
                      <Button className="mt-4" variant="secondary" onClick={() => change.mutate(p.code)} disabled={change.isPending}>
                        {t("billing.switchTo", { name: p.name })}
                      </Button>
                    ) : null}
                  </div>
                );
              })}
            </div>
            <Notice tone="bad" className="mt-3" lines={change.isError ? errorLines(change.error) : []} />
            <p className="mt-3 text-xs text-muted">
              {t("billing.provider", { provider: billing.data.provider })}
              {!isOwner && ` ${t("billing.ownerOnly")}`}
            </p>
          </Card>
        </div>
      )}
    </>
  );
}
