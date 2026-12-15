/** "Buy credits" on the Billing page: Razorpay Standard Checkout. The api makes the order and
 * checks the payment signature; the browser only opens Razorpay's own payment window. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Coins, Lock, Sparkles } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { createCreditOrder, listCreditPacks, verifyCreditPayment, type CreditPack, type RazorpayResult } from "../../api/billing";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, Notice, cn } from "../../components/kit";

const CHECKOUT_JS = "https://checkout.razorpay.com/v1/checkout.js";

interface RazorpayInstance {
  open: () => void;
  on: (event: "payment.failed", cb: (e: { error?: { description?: string } }) => void) => void;
}
declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => RazorpayInstance;
  }
}

let loading: Promise<void> | null = null;
function loadCheckout(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  loading ??= new Promise<void>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = CHECKOUT_JS;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => {
      loading = null;
      reject(new Error("Couldn't load Razorpay. Check your connection."));
    };
    document.body.appendChild(s);
  });
  return loading;
}

const inr = (n: number) => n.toLocaleString("en-IN");

export function BuyCredits({ canBuy }: { canBuy: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { me } = useAuth();
  const packs = useQuery({ queryKey: ["credit-packs"], queryFn: listCreditPacks });
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const best = packs.data?.packs.length ? packs.data.packs[Math.min(1, packs.data.packs.length - 1)]?.code : undefined;

  const verify = useMutation({
    mutationFn: verifyCreditPayment,
    onSuccess: (r) => {
      setMsg({ tone: "ok", text: t("buy.added", { n: r.credits }) });
      void qc.invalidateQueries({ queryKey: ["billing"] });
    },
    onError: (e) => setMsg({ tone: "bad", text: errorLines(e).join(" ") }),
  });
  const buy = useMutation({
    mutationFn: async (pack: CreditPack) => {
      await loadCheckout();
      return createCreditOrder(pack.code);
    },
    onSuccess: (order) => {
      if (!window.Razorpay) return;
      const rzp = new window.Razorpay({
        key: order.key_id,
        amount: order.amount_paise,
        currency: order.currency,
        order_id: order.order_id,
        name: "Vakta",
        description: order.name,
        prefill: { name: me?.user.full_name ?? "", email: me?.user.email ?? "" },
        theme: { color: getComputedStyle(document.documentElement).getPropertyValue("--vk-accent").trim() || "#7c5cff" },
        handler: (r: RazorpayResult) => verify.mutate(r),
        modal: { ondismiss: () => setMsg({ tone: "bad", text: t("buy.cancelled") }) },
      });
      rzp.on("payment.failed", (e) => setMsg({ tone: "bad", text: e.error?.description ?? t("buy.failed") }));
      rzp.open();
    },
    onError: (e) => setMsg({ tone: "bad", text: errorLines(e).join(" ") }),
  });

  if (!packs.data) return null;
  return (
    <Card
      title={t("buy.title")}
      action={
        <span className="inline-flex items-center gap-1.5 text-xs text-muted">
          <Lock className="size-3.5" aria-hidden />
          {t("buy.secure")}
        </span>
      }
    >
      <p className="mb-4 text-sm text-muted">{t("buy.subtitle")}</p>
      {!packs.data.enabled && <Notice tone="info" title={t("buy.offTitle")} lines={[t("buy.off")]} />}
      {msg && <Notice tone={msg.tone === "ok" ? "ok" : "bad"} lines={[msg.text]} />}
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        {packs.data.packs.map((p) => {
          const featured = p.code === best;
          return (
            <div
              key={p.code}
              className={cn(
                "relative flex flex-col gap-3 rounded-2xl border p-4 transition",
                featured ? "border-accent bg-accent-soft shadow-pop" : "border-line hover:border-accent/50",
              )}
            >
              {featured && (
                <span className="absolute -top-2.5 left-4 inline-flex items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[11px] font-semibold text-white">
                  <Sparkles className="size-3" aria-hidden />
                  {t("buy.popular")}
                </span>
              )}
              <div className="flex items-center gap-2">
                <span className="grid size-9 place-items-center rounded-xl bg-accent/15 text-accent">
                  <Coins className="size-5" aria-hidden />
                </span>
                <div>
                  <p className="text-lg leading-tight font-bold">{t("buy.credits", { n: inr(p.credits) })}</p>
                  <p className="text-xs text-muted">{t("buy.minutes", { n: inr(p.credits) })}</p>
                </div>
              </div>
              <p className="text-2xl font-bold">
                ₹{inr(p.rupees)}
                <span className="ml-1.5 text-xs font-normal text-muted">{t("buy.perCredit", { v: (p.rupees / p.credits).toFixed(2) })}</span>
              </p>
              <Button
                variant={featured ? "primary" : "secondary"}
                disabled={!canBuy || !packs.data.enabled || buy.isPending || verify.isPending}
                onClick={() => {
                  setMsg(null);
                  buy.mutate(p);
                }}
              >
                {buy.isPending && buy.variables?.code === p.code ? t("buy.opening") : t("buy.buy")}
              </Button>
            </div>
          );
        })}
      </div>
      {!canBuy && <p className="mt-3 text-xs text-muted">{t("buy.adminsOnly")}</p>}
      {verify.isPending && <p className="mt-3 text-sm text-muted">{t("buy.verifying")}</p>}
    </Card>
  );
}
