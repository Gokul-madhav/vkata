/** A monthly add-on (first: incoming calls) on Billing and on the agent's Incoming calls tab:
 * paid until when, its price, and Buy / Renew through Razorpay (30 days per payment; paying
 * early adds on after the current end). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, PhoneIncoming } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { listAddons, orderAddon, verifyCreditPayment } from "../../api/billing";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Notice, StatusPill, cn } from "../../components/kit";
import { dateOnly } from "../../lib/format";
import { loadCheckout, openCheckout } from "../../lib/razorpay";

const SOON_DAYS = 5;

export function AddonCard({ code, canBuy, compact }: { code: string; canBuy: boolean; compact?: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { me } = useAuth();
  const addons = useQuery({ queryKey: ["addons"], queryFn: listAddons });
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [now] = useState(() => Date.now());
  const done = () => {
    void qc.invalidateQueries({ queryKey: ["addons"] });
    void qc.invalidateQueries({ queryKey: ["inbound"] });
    void qc.invalidateQueries({ queryKey: ["payments"] });
  };
  const verify = useMutation({
    mutationFn: verifyCreditPayment,
    onSuccess: (r) => {
      setMsg({ tone: "ok", text: t("addon.paid", { date: dateOnly(r.ends_at) }) });
      done();
    },
    onError: (e) => setMsg({ tone: "bad", text: errorLines(e).join(" ") }),
  });
  const buy = useMutation({
    mutationFn: async () => {
      await loadCheckout();
      return orderAddon(code);
    },
    onSuccess: (order) =>
      openCheckout(
        order,
        { name: me?.user.full_name ?? "", email: me?.user.email ?? "" },
        {
          paid: (r) => verify.mutate(r),
          dismissed: () => setMsg({ tone: "bad", text: t("buy.cancelled") }),
          failed: (m) => setMsg({ tone: "bad", text: m ?? t("buy.failed") }),
        },
      ),
    onError: (e) => setMsg({ tone: "bad", text: errorLines(e).join(" ") }),
  });

  const a = addons.data?.find((x) => x.code === code);
  if (!a || !a.required) return null; // free on this server: nothing to buy
  const daysLeft = a.active_until ? Math.ceil((new Date(a.active_until).getTime() - now) / 86_400_000) : 0;
  const soon = a.active && daysLeft <= SOON_DAYS;
  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-card border p-4 sm:p-5",
        !a.active ? "border-warn/40 bg-warn-bg/40" : soon ? "border-warn/40 bg-surface" : "border-line bg-surface",
        !compact && "shadow-card",
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent/15 text-accent">
            <PhoneIncoming className="size-5" aria-hidden />
          </span>
          <div>
            <p className="flex flex-wrap items-center gap-2 font-semibold">
              {t("addon.title", { name: a.name })}
              {a.active ? (
                <StatusPill tone={soon ? "warn" : "ok"}>{t("addon.activeUntil", { date: dateOnly(a.active_until) })}</StatusPill>
              ) : (
                <StatusPill tone="warn">{t("addon.inactive")}</StatusPill>
              )}
            </p>
            <p className="mt-0.5 text-sm text-muted">
              {a.active ? (soon ? t("addon.endsSoon", { n: daysLeft }) : t("addon.what")) : t("addon.needed")}
            </p>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1">
          <p className="text-xl font-bold">
            ₹{a.rupees.toLocaleString("en-IN")}
            <span className="ml-1 text-xs font-normal text-muted">{t("addon.per", { n: a.days })}</span>
          </p>
          {canBuy && (
            <Button
              size="sm"
              icon={<CalendarClock className="size-4" aria-hidden />}
              disabled={!a.payments_enabled || buy.isPending || verify.isPending}
              onClick={() => {
                setMsg(null);
                buy.mutate();
              }}
            >
              {buy.isPending ? t("buy.opening") : a.active ? t("addon.renew", { n: a.days }) : t("addon.buy", { n: a.days })}
            </Button>
          )}
        </div>
      </div>
      {!a.payments_enabled && <p className="text-xs text-muted">{t("buy.off")}</p>}
      {!canBuy && <p className="text-xs text-muted">{t("buy.adminsOnly")}</p>}
      {verify.isPending && <p className="text-sm text-muted">{t("buy.verifying")}</p>}
      {msg && <Notice tone={msg.tone} lines={[msg.text]} />}
    </div>
  );
}
