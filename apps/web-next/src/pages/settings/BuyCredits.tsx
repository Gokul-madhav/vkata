/** "Buy credits" on the Billing page: Razorpay Standard Checkout. The api makes the order and
 * checks the payment signature; the browser only opens Razorpay's own payment window. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Coins, Lock, Sparkles } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { createCreditOrder, listCreditPacks, verifyCreditPayment, type CreditPack } from "../../api/billing";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, Notice, cn } from "../../components/kit";
import { loadCheckout, openCheckout } from "../../lib/razorpay";
import { AgreeLine } from "../legal/AgreeLine";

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
      for (const key of ["billing", "billing-details", "payments"]) void qc.invalidateQueries({ queryKey: [key] });
    },
    onError: (e) => setMsg({ tone: "bad", text: errorLines(e).join(" ") }),
  });
  const buy = useMutation({
    mutationFn: async (pack: CreditPack) => {
      await loadCheckout();
      return createCreditOrder(pack.code);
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
      {!packs.data.enabled && <Notice tone="info" title={t("buy.offTitle")}>
          {t("buy.off")}{" "}
          <Link to="/contact" className="font-medium text-accent hover:underline">
            {t("buy.contact")}
          </Link>
        </Notice>}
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
                <span className="absolute -top-2.5 left-4 inline-flex items-center gap-1 rounded-full bg-accent px-2 py-0.5 text-[11px] font-semibold text-accent-ink">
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
              {canBuy && (
                <Button
                  variant={featured ? "primary" : "secondary"}
                  disabled={!packs.data.enabled || buy.isPending || verify.isPending}
                  onClick={() => {
                    setMsg(null);
                    buy.mutate(p);
                  }}
                >
                  {buy.isPending && buy.variables?.code === p.code ? t("buy.opening") : t("buy.buy")}
                </Button>
              )}
            </div>
          );
        })}
      </div>
      {canBuy ? (
        <div className="mt-4">
          <AgreeLine k="buy.agree" />
        </div>
      ) : (
        <p className="mt-4 text-sm text-muted">{t("buy.adminsOnly")}</p>
      )}
      {verify.isPending && <p className="mt-3 text-sm text-muted">{t("buy.verifying")}</p>}
    </Card>
  );
}
