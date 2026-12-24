/** Billing & usage: credits left and how long they last, where they went, plans, payments. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Gauge, History, RefreshCw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { getBilling, getBillingDetails, refreshUsage, type Billing, type BillingDetails, type Meter } from "../../api/billing";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, ErrorState, LoadingBlock, Notice, PageHeader, StatusPill, Tabs, cn } from "../../components/kit";
import { credits, dateOnly, num } from "../../lib/format";
import { useValueLabel } from "../../lib/labels";
import { PaymentsTab, PlansTab } from "./BillingPlans";
import { DailyChart, ShareTable, UsageTab } from "./BillingUsage";

const DAY = 86_400_000;
const TABS = ["overview", "usage", "plans", "payments"] as const;
type Tab = (typeof TABS)[number];

function Fact({ icon, label, value, note }: { icon: ReactNode; label: string; value: string; note?: string }) {
  return (
    <div className="flex gap-3">
      <span className="mt-0.5 text-accent [&_svg]:size-5">{icon}</span>
      <div>
        <p className="text-xs text-muted">{label}</p>
        <p className="font-semibold tabular-nums">{value}</p>
        {note && <p className="text-xs text-muted">{note}</p>}
      </div>
    </div>
  );
}

function Credits({ b, d, canBuy, onPlans }: { b: Billing; d: BillingDetails; canBuy: boolean; onPlans: () => void }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const [now] = useState(() => Date.now());
  const total = d.plan_credits + d.bought_credits;
  const free = Number(b.plan.price_inr_month) === 0; // its credits come once, not every month
  const other = d.other.reduce((a, x) => a + x.credits, 0);
  const calls = Math.max(0, d.used_credits - other);
  const left = Math.max(0, total - d.used_credits);
  const width = (n: number) => `${total > 0 ? Math.min(100, (n / total) * 100) : 0}%`;

  const end = new Date(b.period_end).getTime();
  // From the first use: days before the business started would make the pace look tiny.
  const days = (now - new Date(d.first_use_at ?? b.period_start).getTime()) / DAY;
  const pace = days >= 3 ? d.used_credits / days : null; // the first days say too little
  const outAt = pace ? now + (left / pace) * DAY : Infinity;
  const paceNote =
    pace === null
      ? t("billing.paceEarly")
      : left === 0
        ? undefined
        : outAt < (free ? now + 365 * DAY : end)
          ? t("billing.paceOut", { date: dateOnly(new Date(outAt).toISOString()) })
          : t(free ? "billing.paceOkFree" : "billing.paceOk");
  const legend = [
    { key: "calls", text: t("billing.usedCalls"), n: calls, dot: "bg-series-1" },
    { key: "other", text: t("billing.usedOther"), n: other, dot: "bg-series-2" },
    { key: "left", text: t("billing.left"), n: left, dot: "border border-muted bg-surface-2" },
  ];
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm text-muted">{t(free ? "billing.creditsLeftFree" : "billing.creditsLeft")}</p>
          <p className="mt-1 text-4xl font-semibold tracking-tight tabular-nums">
            {num(left, 1)} <span className="text-lg font-normal text-muted">{t("billing.ofTotal", { n: num(total) })}</span>
          </p>
          <p className="mt-1 text-sm text-muted">{t("billing.includes", { plan: num(d.plan_credits), bought: num(d.bought_credits) })}</p>
          {free && d.plan_credits === 0 && <p className="mt-1 text-sm text-muted">{t("billing.firstOnly")}</p>}
        </div>
        <div className="flex flex-col gap-3 sm:items-end">
          <p className="flex items-center gap-2 font-semibold">
            {t("billing.plan", { name: b.plan.name })}
            <StatusPill tone={b.status === "cancelled" || b.status === "past_due" ? "bad" : "ok"}>{label(b.status)}</StatusPill>
          </p>
          {canBuy ? <Button onClick={onPlans}>{t("billing.buyCredits")}</Button> : <p className="max-w-56 text-xs text-muted sm:text-right">{t("buy.adminsOnly")}</p>}
        </div>
      </div>
      <div
        className="mt-5 flex h-3 gap-0.5 overflow-hidden rounded-full bg-surface-2"
        role="meter"
        aria-label={t(free ? "billing.creditsLeftFree" : "billing.creditsLeft")}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={left}
      >
        <span className="bg-series-1" style={{ width: width(calls) }} />
        <span className="bg-series-2" style={{ width: width(other) }} />
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {legend.map((l) => (
          <li key={l.key} className="flex items-center gap-2">
            <span className={cn("size-2.5 rounded-full", l.dot)} aria-hidden />
            <span className="text-muted">{l.text}</span>
            <span className="font-medium tabular-nums">{credits(l.n)}</span>
          </li>
        ))}
      </ul>
      <div className="mt-5 grid gap-4 border-t border-line pt-5 text-sm sm:grid-cols-3">
        <Fact icon={<Gauge aria-hidden />} label={t("billing.pace")} value={pace === null ? "—" : t("billing.paceDay", { n: credits(pace) })} note={paceNote} />
        <Fact icon={<History aria-hidden />} label={t("billing.lastMonth")} value={t("billing.lastMonthUsed", { n: credits(d.previous_used) })} />
        <Fact
          icon={<CalendarClock aria-hidden />}
          label={t("billing.thisMonth")}
          value={`${dateOnly(b.period_start)} – ${dateOnly(new Date(end - DAY).toISOString())}`}
          note={t(free ? "billing.freeOnce" : "billing.resets", { date: dateOnly(b.period_end) })}
        />
      </div>
    </Card>
  );
}

function Limit({ label, m }: { label: string; m: Meter }) {
  const { t } = useTranslation();
  const share = m.limit > 0 ? m.used / m.limit : 0;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span>{label}</span>
        <span className="font-semibold tabular-nums">
          {num(m.used)} <span className="font-normal text-muted">/ {num(m.limit)}</span>
        </span>
      </div>
      <div className="mt-2 h-2 rounded-full bg-surface-2" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={m.limit} aria-valuenow={m.used}>
        <div className="h-2 rounded-full bg-series-1" style={{ width: `${Math.min(100, share * 100)}%` }} />
      </div>
      {share >= 1 && (
        <div className="mt-2">
          <StatusPill tone="warn">{t("billing.limitReached")}</StatusPill>
        </div>
      )}
    </div>
  );
}

function Overview({ b, d, canBuy, go }: { b: Billing; d: BillingDetails; canBuy: boolean; go: (t: Tab) => void }) {
  const { t } = useTranslation();
  const total = d.plan_credits + d.bought_credits;
  const low = !b.blocked && total > 0 && (total - d.used_credits) / total <= 0.2;
  const rows = [...d.by_type, ...d.other].sort((x, y) => y.credits - x.credits);
  return (
    <div className="flex flex-col gap-5">
      {b.blocked_message && <Notice tone="warn" title={t("billing.paused")} lines={[b.blocked_message, t("billing.pausedNote")]} />}
      {low && <Notice tone="warn" title={t("billing.low")} lines={[t("billing.lowBody")]} />}
      <Credits b={b} d={d} canBuy={canBuy} onPlans={() => go("plans")} />
      <div className="grid items-start gap-5 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <ShareTable title={t("billing.where")} rows={rows} total={d.used_credits} empty={t("billing.nothing")} />
        </div>
        <Card
          title={t("billing.limits")}
          className="lg:col-span-2"
          action={
            <Button size="sm" variant="secondary" onClick={() => go("plans")}>
              {t("billing.seePlans")}
            </Button>
          }
        >
          <div className="flex flex-col gap-5">
            <Limit label={t("billing.concurrent")} m={b.concurrent_calls} />
            <Limit label={t("billing.agents")} m={b.agents} />
            <Limit label={t("billing.seats")} m={b.seats} />
          </div>
        </Card>
      </div>
      <DailyChart b={b} />
    </div>
  );
}

export function BillingPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const isOwner = org ? atLeast(org.role, "owner") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling });
  const details = useQuery({ queryKey: ["billing-details"], queryFn: getBillingDetails });
  const refresh = useMutation({
    mutationFn: refreshUsage,
    onSuccess: (b) => {
      qc.setQueryData(["billing"], b);
      void qc.invalidateQueries({ queryKey: ["billing-details"] });
    },
  });
  const tabs = TABS.filter((x) => x !== "payments" || isAdmin);
  const tab = tabs.find((x) => x === params.get("tab")) ?? "overview";
  const go = (x: Tab) => setParams(x === "overview" ? {} : { tab: x });
  const failed = [billing, details].find((q) => q.isError);
  const b = billing.data;
  const d = details.data;

  return (
    <>
      <PageHeader
        title={t("billing.title")}
        subtitle={t("billing.subtitle")}
        actions={
          isAdmin &&
          b && (
            <Button variant="secondary" icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => refresh.mutate()} disabled={refresh.isPending}>
              {refresh.isPending ? t("billing.refreshing") : t("billing.refresh")}
            </Button>
          )
        }
      />
      <Notice tone="bad" className="mb-4" lines={refresh.isError ? errorLines(refresh.error) : []} />
      <Tabs label={t("billing.title")} tabs={tabs.map((x) => ({ value: x, label: t(`billing.tabs.${x}`) }))} value={tab} onChange={go}>
        {tab === "payments" ? (
          <PaymentsTab />
        ) : failed ? (
          <ErrorState error={failed.error} onRetry={() => void failed.refetch()} />
        ) : !b || !d ? (
          <LoadingBlock rows={4} />
        ) : tab === "usage" ? (
          <UsageTab b={b} d={d} />
        ) : tab === "plans" ? (
          <PlansTab b={b} d={d} isOwner={isOwner} isAdmin={isAdmin} />
        ) : (
          <Overview b={b} d={d} canBuy={isAdmin} go={go} />
        )}
      </Tabs>
    </>
  );
}
