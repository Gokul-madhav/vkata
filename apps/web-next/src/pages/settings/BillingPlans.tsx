/** The Plans and Payments tabs of Billing. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { changePlan, listPayments, listPlans, orderPlan, verifyCreditPayment, type Billing, type BillingDetails, type Payment, type Plan } from "../../api/billing";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, ConfirmDialog, DataTable, Notice, StatusPill, cn, useToast, type Column } from "../../components/kit";
import { csvDate, dateOnly, dateTime, num } from "../../lib/format";
import { collectPages } from "../../lib/exportRows";
import { loadCheckout, openCheckout } from "../../lib/razorpay";
import { AddonCard } from "./AddonCard";
import { BuyCredits } from "./BuyCredits";

function Plans({ b, d, isOwner, isAdmin }: { b: Billing; d: BillingDetails; isOwner: boolean; isAdmin: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const plans = useQuery({ queryKey: ["billing-plans"], queryFn: listPlans });
  const [next, setNext] = useState<Plan | null>(null);
  const change = useMutation({
    mutationFn: changePlan,
    onSuccess: (p) => {
      toast(t("billing.switched", { name: p.name }));
      refresh();
    },
  });
  const { me } = useAuth();
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const refresh = () => {
    for (const key of ["billing", "billing-details", "payments"]) void qc.invalidateQueries({ queryKey: [key] });
  };
  const bad = (text: string) => setMsg({ tone: "bad", text });
  const verify = useMutation({
    mutationFn: verifyCreditPayment,
    onSuccess: (r) => {
      setMsg({ tone: "ok", text: t("billing.planPaid", { date: dateOnly(r.ends_at) }) });
      refresh();
    },
    onError: (e) => bad(errorLines(e).join(" ")),
  });
  const buy = useMutation({
    mutationFn: async (code: string) => {
      await loadCheckout();
      return orderPlan(code);
    },
    onSuccess: (order) =>
      openCheckout(
        order,
        { name: me?.user.full_name ?? "", email: me?.user.email ?? "" },
        { paid: (r) => verify.mutate(r), dismissed: () => bad(t("buy.cancelled")), failed: (m) => bad(m ?? t("buy.failed")) },
      ),
    onError: (e) => bad(errorLines(e).join(" ")),
  });
  // Free switching is only for servers that allow it (local trials); otherwise a plan is paid.
  const canSwitch = isOwner && b.self_serve;
  const canBuy = !b.self_serve && isAdmin && b.payments_enabled;
  const busy = change.isPending || buy.isPending || verify.isPending;
  const warnings = next
    ? [
        b.self_serve && d.used_credits >= next.minutes_per_month + d.bought_credits ? t("billing.overCredits") : "",
        b.agents.used > next.max_agents ? t("billing.overAgents", { used: b.agents.used, limit: next.max_agents }) : "",
        b.seats.used > next.max_seats ? t("billing.overSeats", { used: b.seats.used, limit: next.max_seats }) : "",
      ].filter(Boolean)
    : [];
  return (
    <Card title={t("billing.plans")}>
      <div className="grid gap-4 md:grid-cols-3">
        {(plans.data ?? []).map((p) => {
          const current = p.code === b.plan.code;
          const free = Number(p.price_inr_month) === 0;
          const lines = [
            t(free ? "billing.planOnce" : "billing.planMinutes", { n: num(p.minutes_per_month) }),
            t("billing.planConcurrent", { n: p.max_concurrent_calls }),
            t("billing.planAgents", { count: p.max_agents }),
            t("billing.planSeats", { count: p.max_seats }),
          ];
          return (
            <div key={p.code} className={cn("flex flex-col rounded-card border p-5", current ? "border-accent bg-accent-soft" : "border-line")}>
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-semibold">{p.name}</h3>
                {current && <StatusPill tone="ok">{t("billing.current")}</StatusPill>}
              </div>
              <p className="mt-2 text-2xl font-semibold tabular-nums">{free ? t("billing.free") : t("billing.perMonth", { price: num(p.price_inr_month) })}</p>
              <ul className="mt-4 flex flex-1 flex-col gap-2 text-sm">
                {lines.map((l) => (
                  <li key={l} className="flex items-start gap-2">
                    <Check className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden />
                    {l}
                  </li>
                ))}
              </ul>
              {current && b.paid_until && <p className="mt-4 text-xs text-muted">{t("billing.paidUntil", { date: dateOnly(b.paid_until) })}</p>}
              {!current && canSwitch && (
                <Button className="mt-5" variant="secondary" onClick={() => setNext(p)} disabled={busy}>
                  {t("billing.switchTo", { name: p.name })}
                </Button>
              )}
              {!free && canBuy && (!current || b.paid_until) && (
                <Button className="mt-5" variant={current ? "secondary" : "primary"} onClick={() => setNext(p)} disabled={busy}>
                  {current ? t("billing.addMonth") : t("billing.buyPlan", { name: p.name })}
                </Button>
              )}
            </div>
          );
        })}
      </div>
      <Notice tone="bad" className="mt-3" lines={[plans, change].flatMap((q) => (q.isError ? errorLines(q.error) : []))} />
      {verify.isPending && <p className="mt-3 text-sm text-muted">{t("buy.verifying")}</p>}
      {msg && <Notice tone={msg.tone} className="mt-3" lines={[msg.text]} />}
      <p className="mt-4 text-xs text-muted">
        {b.self_serve ? (isOwner ? t("billing.planNote") : t("billing.ownerOnly")) : !b.payments_enabled ? t("buy.off") : isAdmin ? t("billing.planPrepaid") : t("buy.adminsOnly")}
      </p>
      <ConfirmDialog
        open={next !== null}
        onClose={() => setNext(null)}
        onConfirm={() => {
          setMsg(null);
          if (next) (b.self_serve ? change : buy).mutate(next.code);
          setNext(null);
        }}
        title={t(b.self_serve ? "billing.switchTitle" : "billing.buyTitle", { name: next?.name ?? "" })}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>
            {b.self_serve || !next
              ? t("billing.switchBody")
              : t(next.code === b.plan.code ? "billing.addMonthBody" : "billing.buyBody", { price: num(next.price_inr_month) })}
          </p>
          {!b.self_serve && b.paid_until && next && next.code !== b.plan.code && (
            <Notice tone="warn" lines={[t("billing.losesPlan", { name: b.plan.name, date: dateOnly(b.paid_until) })]} />
          )}
          <Notice tone="warn" lines={warnings} />
        </div>
      </ConfirmDialog>
    </Card>
  );
}

export function PlansTab({ b, d, isOwner, isAdmin }: { b: Billing; d: BillingDetails; isOwner: boolean; isAdmin: boolean }) {
  return (
    <div className="flex flex-col gap-5">
      <BuyCredits canBuy={isAdmin} />
      <AddonCard code="inbound" canBuy={isAdmin} />
      <Plans b={b} d={d} isOwner={isOwner} isAdmin={isAdmin} />
    </div>
  );
}

const TONE = { paid: "ok", failed: "bad", created: "neutral" } as const;

export function PaymentsTab() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["payments", page], queryFn: () => listPayments(page), placeholderData: keepPreviousData });
  const item = (p: Payment) => (p.kind === "plan" ? t("billing.pay.plan", { name: p.pack.charAt(0).toUpperCase() + p.pack.slice(1) }) : p.pack === "carried_over" ? t("billing.pay.carried", { n: num(p.credits) }) : p.pack === "admin_set" ? t("billing.pay.adjusted", { n: `${p.credits > 0 ? "+" : ""}${num(p.credits)}` }) : p.pack === "refund" ? t("billing.pay.takenBack", { n: num(-p.credits) }) : p.kind === "credits" ? t("billing.pay.credits", { n: num(p.credits) }) : t(`billing.pay.${p.kind}`, { defaultValue: p.kind }));
  const amount = (p: Payment) => (p.pack === "refund" ? "—" : p.free ? t("billing.pay.free") : `₹${num(p.amount_paise / 100, 2)}`);
  const by = (p: Payment) => (p.pack === "refund" ? "—" : p.free ? t("billing.pay.given") : (p.bought_by ?? "—"));
  const status = (p: Payment) => (p.refunded ? t("billing.pay.st.refunded") : p.pack === "refund" ? t("billing.pay.st.done") : t(`billing.pay.st.${p.status}`));
  const columns: Column<Payment>[] = [
    { key: "at", header: t("billing.pay.date"), cell: (p) => <span className="whitespace-nowrap">{dateTime(p.at)}</span>, csv: (p) => csvDate(p.at), optional: false },
    {
      key: "item",
      header: t("billing.pay.item"),
      cell: (p) => (
        <>
          <span className="font-medium">{item(p)}</span>
          {p.starts_at && p.ends_at && (
            <span className="block text-xs text-muted">{t("billing.pay.covers", { from: dateOnly(p.starts_at), to: dateOnly(p.ends_at) })}</span>
          )}
        </>
      ),
      csv: item,
      optional: false,
    },
    { key: "amount", header: t("billing.pay.amount"), align: "right", cell: amount, csv: (p) => p.amount_paise / 100 },
    { key: "status", header: t("billing.pay.status"), cell: (p) => <StatusPill tone={p.refunded ? "neutral" : TONE[p.status]}>{status(p)}</StatusPill>, csv: status },
    { key: "by", header: t("billing.pay.by"), hideBelow: "md", cell: by, csv: by },
    { key: "id", header: t("billing.pay.id"), hideBelow: "md", cell: (p) => <code className="text-xs">{p.payment_id ?? "—"}</code>, csv: (p) => p.payment_id },
  ];
  return (
    <div className="flex flex-col gap-3">
      <DataTable
        id="payments"
        caption={t("billing.pay.title")}
        columns={columns}
        rows={q.data?.items}
        rowKey={(p) => p.id}
        exportName="vakta-payments"
        exportAll={() => collectPages(listPayments)}
        loading={q.isPending}
        error={q.error}
        onRetry={() => void q.refetch()}
        empty={{ title: t("billing.pay.empty"), body: t("billing.pay.emptyBody") }}
        pagination={q.data && { page, pageSize: q.data.page_size, total: q.data.total, onPage: setPage }}
      />
      <p className="text-xs text-muted">{t("billing.pay.help")}</p>
    </div>
  );
}
