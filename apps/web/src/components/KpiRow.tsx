import type { AnalyticsSummary } from "../api/analytics";
import { pct, seconds } from "../lib/format";
import { StatTile } from "./charts";

export function KpiRow({ a }: { a: AnalyticsSummary }) {
  const t = a.totals;
  const perCall = a.cost.per_call ? Number(a.cost.per_call) : null;
  // Plivo sends no currency; small amounts keep 4 decimals so they don't round to 0.
  const digits = perCall !== null && perCall < 1 ? 4 : 2;
  const onlyInr = a.cost.currencies.length === 1 && a.cost.currencies[0] === "INR";
  const cost =
    perCall === null
      ? "—"
      : onlyInr
        ? `₹${perCall.toFixed(digits)}`
        : `${perCall.toFixed(digits)} ${a.cost.currencies.join("/")}`.trim();
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <StatTile label="Calls" value={t.calls} hint={`${t.dialled} dialled`} />
      <StatTile label="Answer rate" value={pct(t.answer_rate)} hint={`${t.answered} answered`} />
      <StatTile label="Completed" value={t.successful} hint={`${t.failed} failed · ${t.no_answer} no answer · ${t.busy} busy`} />
      <StatTile label="Avg talk time" value={seconds(t.avg_duration_s)} />
      <StatTile label="Minutes" value={t.total_minutes} hint="billed" />
      <StatTile label="Latency p50" value={a.latency.p50_ms !== null ? `${(a.latency.p50_ms / 1000).toFixed(2)} s` : "—"} hint={`p95 ${a.latency.p95_ms !== null ? `${(a.latency.p95_ms / 1000).toFixed(2)} s` : "—"} · ${a.latency.turns} turns`} />
      <StatTile label="Cost per call" value={cost} hint={`${a.cost.calls_with_cost} calls with cost`} />
      <StatTile label="Satisfaction" value={a.satisfaction.average ?? "—"} hint={`AI estimate · ${a.satisfaction.calls} calls`} />
    </div>
  );
}
