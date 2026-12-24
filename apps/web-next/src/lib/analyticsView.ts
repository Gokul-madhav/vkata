import { humanize } from "../api/calls";
import { LOCALE } from "./format";

export function ordered(dist: Record<string, number>, order?: string[]) {
  const keys = order ? [...order.filter((k) => k in dist), ...Object.keys(dist).filter((k) => !order.includes(k))] : Object.keys(dist).sort((a, b) => (dist[b] ?? 0) - (dist[a] ?? 0));
  return keys.map((k) => ({ key: k, label: humanize(k), value: dist[k] ?? 0 }));
}

export const TREND_SERIES = [
  { key: "calls", label: "Calls", stroke: "stroke-series-1", fill: "bg-series-1 fill-series-1" },
  { key: "answered", label: "Answered", stroke: "stroke-series-2", fill: "bg-series-2 fill-series-2" },
];

export function formatPeriod(bucket: string) {
  return (p: string) => {
    const d = new Date(`${p}T00:00:00`);
    if (bucket === "month") return d.toLocaleDateString(LOCALE, { month: "short", year: "numeric" });
    return d.toLocaleDateString(LOCALE, { day: "numeric", month: "short" });
  };
}

