/** The Plans and Payments tabs of Billing. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { changePlan, listPayments, listPlans, type Billing, type BillingDetails, type Payment, type Plan } from "../../api/billing";
import { errorLines } from "../../api/client";
import { Button, Card, ConfirmDialog, DataTable, Notice, StatusPill, cn, useToast, type Column } from "../../components/kit";
import { dateOnly, dateTime, num } from "../../lib/format";
import { AddonCard } from "./AddonCard";
import { BuyCredits } from "./BuyCredits";

function Plans({ b, d, isOwner }: { b: Billing; d: BillingDetails; isOwner: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const plans = useQuery({ queryKey: ["billing-plans"], queryFn: listPlans });
  const [next, setNext] = useState<Plan | null>(null);
  const change = useMutation({
    mutationFn: changePlan,
    onSuccess: (p) => {
      toast(t("billing.switched", { name: p.name }));
      for (const key of ["billing", "billing-details"]) void qc.invalidateQueries({ queryKey: [key] });
    },
  });
  const canSwitch = isOwner && b.self_serve;
  const warnings = next
    ? [
        d.used_credits >= next.minutes_per_month + d.bought_credits ? t("billing.overCredits") : "",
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
            t("billing.planMinutes", { n: num(p.minutes_per_month) }),
            t("billing.planConcurrent", { n: p.max_concurrent_calls }),
            t("billing.planAgents", { n: p.max_agents }),
            t("billing.planSeats", { n: p.max_seats }),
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
              {!current && canSwitch && (
                <Button className="mt-5" variant="secondary" onClick={() => setNext(p)} disabled={change.isPending}>
                  {t("billing.switchTo", { name: p.name })}
                </Button>
              )}
            </div>
          );
        })}
      </div>
      <Notice tone="bad" className="mt-3" lines={[plans, change].flatMap((q) => (q.isError ? errorLines(q.error) : []))} />
      <p className="mt-4 text-xs text-muted">{!b.self_serve ? t("billing.planContact") : isOwner ? t("billing.planNote") : t("billing.ownerOnly")}</p>
      <ConfirmDialog
        open={next !== null}
        onClose={() => setNext(null)}
        onConfirm={() => {
          if (next) change.mutate(next.code);
          setNext(null);
        }}
        title={t("billing.switchTitle", { name: next?.name ?? "" })}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>{t("billing.switchBody")}</p>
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
      <Plans b={b} d={d} isOwner={isOwner} />
    </div>
  );
}

const TONE = { paid: "ok", failed: "bad", created: "neutral" } as const;

export function PaymentsTab() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["payments", page], queryFn: () => listPayments(page), placeholderData: keepPreviousData });
  const item = (p: Payment) => (p.kind === "credits" ? t("billing.pay.credits", { n: num(p.credits) }) : t(`billing.pay.${p.kind}`, { defaultValue: p.kind }));
  const amount = (p: Payment) => (p.free ? t("billing.pay.free") : `₹${num(p.amount_paise / 100, 2)}`);
  const by = (p: Payment) => (p.free ? t("billing.pay.given") : (p.bought_by ?? "—"));
  const status = (p: Payment) => t(`billing.pay.st.${p.status}`);
  const columns: Column<Payment>[] = [
    { key: "at", header: t("billing.pay.date"), cell: (p) => <span className="whitespace-nowrap">{dateTime(p.at)}</span>, csv: (p) => p.at, optional: false },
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
    { key: "status", header: t("billing.pay.status"), cell: (p) => <StatusPill tone={TONE[p.status]}>{status(p)}</StatusPill>, csv: status },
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
