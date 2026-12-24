import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Card } from "./Card";
import { num } from "../../lib/format";
import { cn } from "./cn";

/** Dependency-free charts in the brand palette (--vk-series-1/2, checked in light and dark).
 * Every chart has a hover read-out and a table view, so no number is only in a picture. */

export function ChartCard({
  title,
  action,
  children,
  className,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <Card title={title} action={action} className={className}>
      {children}
    </Card>
  );
}

export interface BarItem {
  key: string;
  label: ReactNode;
  value: number;
}

/** Magnitude by category: horizontal bars, one hue, each labelled with value and share. */
export function BarList({
  items,
  empty,
  format = num,
}: {
  items: BarItem[];
  empty: string;
  format?: (n: number) => string;
}) {
  const max = Math.max(0, ...items.map((i) => i.value));
  if (items.length === 0 || max === 0) return <p className="text-sm text-muted">{empty}</p>;
  const total = items.reduce((a, i) => a + i.value, 0);
  return (
    <ul className="flex flex-col gap-2.5">
      {items.map((i) => {
        const share = total ? Math.round((i.value / total) * 100) : 0;
        return (
          <li key={i.key} className="grid grid-cols-[minmax(6rem,10rem)_1fr_auto] items-center gap-3 text-sm">
            <span className="truncate">{i.label}</span>
            <span className="h-2.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
              <span className="block h-2.5 rounded-full bg-series-1" style={{ width: `${Math.max(2, (i.value / max) * 100)}%` }} />
            </span>
            <span className="min-w-[4.5rem] text-right tabular-nums">
              {format(i.value)} <span className="text-xs text-muted">{share}%</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export interface TrendSeries {
  key: string;
  label: string;
  /** 1 or 2: brand series colour. */
  color: 1 | 2;
}

const STROKE = { 1: "stroke-series-1", 2: "stroke-series-2" } as const;
const FILL = { 1: "fill-series-1 bg-series-1", 2: "fill-series-2 bg-series-2" } as const;

function niceCeil(v: number): number {
  if (v <= 5) return Math.max(2, Math.ceil(v / 2) * 2);
  const mag = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (v <= m * mag) return m * mag;
  return 10 * mag;
}

/** The chart is drawn at its real width, so its text stays readable on a phone. */
function useWidth(fallback: number) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(([entry]) => {
      const w = Math.round(entry?.contentRect.width ?? 0);
      if (w > 0) setWidth(Math.max(240, w));
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Change over time: one y-axis, 2 px lines with markers, crosshair read-out, legend, table. */
export function TrendChart({
  points,
  series,
  xKey,
  formatX = (v: string) => v,
}: {
  points: Record<string, number | string>[];
  series: TrendSeries[];
  xKey: string;
  formatX?: (v: string) => string;
}) {
  const { t } = useTranslation();
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const titleId = useId();
  const [box, W] = useWidth(640);
  if (points.length === 0) return <p ref={box} className="text-sm text-muted">{t("charts.noData")}</p>;

  const H = 200;
  const pad = { l: 36, r: 12, t: 10, b: 24 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const top = niceCeil(Math.max(1, ...points.flatMap((p) => series.map((s) => Number(p[s.key]) || 0))));
  const x = (i: number) => pad.l + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
  const y = (v: number) => pad.t + ih - (v / top) * ih;
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.min(10, Math.floor(iw / 64)))));
  const active = hover !== null ? points[hover] : undefined;

  return (
    <div ref={box}>
      <div className="mb-2 flex flex-wrap items-center gap-4 text-xs text-muted">
        {series.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-1.5">
            <span className={cn("inline-block h-0.5 w-4 rounded", FILL[s.color])} aria-hidden />
            {s.label}
          </span>
        ))}
        <button type="button" className="-my-2 ml-auto inline-flex min-h-10 items-center px-1 font-medium text-accent hover:underline" onClick={() => setTable((v) => !v)}>
          {table ? t("charts.showChart") : t("charts.showTable")}
        </button>
      </div>
      {table ? (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted">
              <th className="py-1 font-medium">{t("charts.period")}</th>
              {series.map((s) => (
                <th key={s.key} className="py-1 text-right font-medium">
                  {s.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={String(p[xKey])} className="border-t border-line">
                <td className="py-1">{formatX(String(p[xKey]))}</td>
                {series.map((s) => (
                  <td key={s.key} className="py-1 text-right tabular-nums">
                    {p[s.key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="block w-full"
            role="img"
            aria-labelledby={titleId}
            onMouseLeave={() => setHover(null)}
            onMouseMove={(e) => {
              const box = e.currentTarget.getBoundingClientRect();
              const px = ((e.clientX - box.left) / box.width) * W;
              const i = points.length === 1 ? 0 : Math.round(((px - pad.l) / iw) * (points.length - 1));
              setHover(Math.min(points.length - 1, Math.max(0, i)));
            }}
          >
            <title id={titleId}>{t("charts.overTime", { what: series.map((s) => s.label).join(", ") })}</title>
            {[0, top / 2, top].map((v) => (
              <g key={v}>
                <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} className="stroke-line" strokeWidth={1} />
                <text x={pad.l - 6} y={y(v) + 4} textAnchor="end" className="fill-muted text-[11px]">
                  {Math.round(v)}
                </text>
              </g>
            ))}
            {points.map((p, i) =>
              // The last date is right-aligned: leave it room, so two dates never run into each other.
              (i % every === 0 && x(points.length - 1) - x(i) >= 84) || i === points.length - 1 ? (
                <text key={i} x={x(i)} y={H - 6} textAnchor={i === points.length - 1 && i > 0 ? "end" : "middle"} className="fill-muted text-[11px]">
                  {formatX(String(p[xKey]))}
                </text>
              ) : null,
            )}
            {hover !== null && (
              <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + ih} className="stroke-muted" strokeWidth={1} strokeDasharray="3 3" />
            )}
            {series.map((s) => (
              <g key={s.key}>
                <polyline
                  fill="none"
                  strokeWidth={2}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  className={STROKE[s.color]}
                  points={points.map((p, i) => `${x(i)},${y(Number(p[s.key]) || 0)}`).join(" ")}
                />
                {points.map((p, i) => (
                  <circle
                    key={i}
                    cx={x(i)}
                    cy={y(Number(p[s.key]) || 0)}
                    r={hover === i ? 5 : 3.5}
                    className={cn(FILL[s.color], "stroke-surface")}
                    strokeWidth={2}
                  />
                ))}
              </g>
            ))}
          </svg>
          {active && hover !== null && (
            <div
              className="pointer-events-none absolute top-0 rounded-card border border-line bg-surface px-3 py-2 text-xs shadow-lg"
              style={{ left: `${Math.min(75, (x(hover) / W) * 100)}%` }}
            >
              <p className="font-medium">{formatX(String(active[xKey]))}</p>
              {series.map((s) => (
                <p key={s.key} className="flex items-center gap-1.5">
                  <span className={cn("inline-block size-2 rounded-full", FILL[s.color])} aria-hidden />
                  {s.label}: <span className="tabular-nums">{active[s.key]}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
