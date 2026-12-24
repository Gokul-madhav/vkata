/** The Usage tab of Billing: where the month's credits went, by type, agent and campaign. */
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { Billing, BillingDetails, Share } from "../../api/billing";
import { Card, ChartCard, TrendChart } from "../../components/kit";
import { formatPeriod } from "../../lib/analyticsView";
import { credits, dateTime, num } from "../../lib/format";

const UNITS: Record<string, string> = { seconds: "s", characters: "chars", minutes: "min", currency: "" };

export function DailyChart({ b }: { b: Billing }) {
  const { t } = useTranslation();
  return (
    <ChartCard title={t("billing.chart")}>
      <TrendChart
        points={b.daily_minutes.map((x) => ({ day: x.day, minutes: Math.round(x.minutes * 100) / 100 }))}
        series={[{ key: "minutes", label: t("billing.callMinutes"), color: 1 }]}
        xKey="day"
        formatX={formatPeriod("day")}
      />
      {b.aggregated_at && <p className="mt-3 text-xs text-muted">{t("billing.updated", { at: dateTime(b.aggregated_at) })}</p>}
    </ChartCard>
  );
}

/** Credits by thing, with its share of all credits used this month. */
export function ShareTable({ title, rows, total, empty, to }: { title: string; rows: Share[]; total: number; empty: string; to?: (key: string) => string }) {
  const { t } = useTranslation();
  return (
    <Card title={title}>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <table className="w-full text-sm">
          <caption className="sr-only">{title}</caption>
          <thead className="text-xs text-muted">
            <tr>
              <th className="pb-2 text-left font-medium">{t("billing.what")}</th>
              <th className="pb-2 pl-4 text-right font-medium">{t("analytics.calls")}</th>
              <th className="pb-2 pl-4 text-right font-medium">{t("billing.credits")}</th>
              <th className="pb-2 pl-4 text-right font-medium">{t("billing.share")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const share = total > 0 ? (r.credits / total) * 100 : 0;
              const name = r.name ?? t(`billing.type.${r.key}`, { defaultValue: r.key });
              return (
                <tr key={r.key} className="border-t border-line">
                  <td className="w-full max-w-0 py-2.5">
                    <span className="block truncate" title={name}>
                      {to ? (
                        <Link to={to(r.key)} className="font-medium hover:underline">
                          {name}
                        </Link>
                      ) : (
                        name
                      )}
                    </span>
                    <span className="mt-1.5 block h-1.5 rounded-full bg-surface-2" aria-hidden>
                      <span className="block h-1.5 rounded-full bg-series-1" style={{ width: `${Math.min(100, Math.max(1, share))}%` }} />
                    </span>
                  </td>
                  <td className="py-2.5 pl-4 text-right tabular-nums">{r.calls ? num(r.calls) : "—"}</td>
                  <td className="py-2.5 pl-4 text-right font-medium tabular-nums">{credits(r.credits)}</td>
                  <td className="py-2.5 pl-4 text-right text-muted tabular-nums">{share > 0 && share < 1 ? "<1" : Math.round(share)}%</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function Technical({ b }: { b: Billing }) {
  const { t } = useTranslation();
  return (
    <details className="rounded-card border border-line bg-surface shadow-card">
      <summary className="cursor-pointer px-5 py-3.5 text-[15px] font-semibold">{t("billing.technical")}</summary>
      <div className="border-t border-line p-5">
        <p className="mb-3 text-sm text-muted">{t("billing.technicalHelp")}</p>
        {b.usage.length === 0 ? (
          <p className="text-sm text-muted">{t("billing.noUsageYet")}</p>
        ) : (
          <table className="w-full text-sm">
            <caption className="sr-only">{t("billing.technical")}</caption>
            <thead className="text-xs text-muted">
              <tr>
                <th className="pb-2 text-left font-medium">{t("billing.what")}</th>
                <th className="pb-2 pl-4 text-right font-medium">{t("billing.thisPeriod")}</th>
                <th className="pb-2 pl-4 text-right font-medium">{t("analytics.calls")}</th>
              </tr>
            </thead>
            <tbody>
              {/* What the AI read and wrote is counted in its own units: no help to a customer. */}
              {b.usage.filter((u) => u.unit !== "tokens").map((u) => (
                <tr key={u.metric} className="border-t border-line">
                  <td className="py-2">
                    {t(`billing.metrics.${u.metric}.label`, { defaultValue: u.metric })}
                    <span className="block text-xs text-muted">{t(`billing.metrics.${u.metric}.help`, { defaultValue: "" })}</span>
                  </td>
                  <td className="py-2 pl-4 text-right whitespace-nowrap tabular-nums">
                    {num(u.quantity, u.unit === "currency" ? 2 : 1)} {UNITS[u.unit] ?? u.unit}
                  </td>
                  <td className="py-2 pl-4 text-right tabular-nums">{num(u.calls)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </details>
  );
}

export function UsageTab({ b, d }: { b: Billing; d: BillingDetails }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-5">
      <DailyChart b={b} />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <ShareTable title={t("billing.byAgent")} rows={d.by_agent} total={d.used_credits} empty={t("billing.nothing")} to={(id) => `/agents/${id}`} />
        <ShareTable title={t("billing.byCampaign")} rows={d.by_campaign} total={d.used_credits} empty={t("billing.noCampaigns")} to={(id) => `/campaigns/${id}`} />
      </div>
      <Technical b={b} />
    </div>
  );
}
