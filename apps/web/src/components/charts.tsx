import { useId, useState, type ReactNode } from "react";

/** Small, dependency-free charts (Phase 8). Colours come from the theme tokens
 *  --color-series-1/2 (dataviz reference palette slots 1-2, validated light and dark).
 *  Text always uses text tokens; every chart has a hover read-out and a table view. */

export function StatTile({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border border-line bg-surface px-4 py-3.5 shadow-xs">
      <p className="truncate text-xs font-medium text-muted">{label}</p>
      <p className="mt-1.5 truncate text-2xl leading-tight font-semibold tracking-tight tabular-nums">{value}</p>
      {hint && <p className="mt-1 line-clamp-2 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export interface BarItem {
  key: string;
  label: string;
  value: number;
}

/** Magnitude by category: horizontal bars, one hue, every bar labelled with its value. */
export function BarList({
  items,
  empty = "No data yet.",
  format = (n: number) => String(n),
}: {
  items: BarItem[];
  empty?: string;
  format?: (n: number) => string;
}) {
  const max = Math.max(0, ...items.map((i) => i.value));
  if (items.length === 0 || max === 0) return <p className="text-sm text-muted">{empty}</p>;
  const total = items.reduce((a, i) => a + i.value, 0);
  return (
    <ul className="flex flex-col gap-2">
      {items.map((i) => {
        const share = total ? Math.round((i.value / total) * 100) : 0;
        return (
          <li key={i.key} className="grid grid-cols-[minmax(6rem,9rem)_1fr_auto] items-center gap-3 text-sm" title={`${i.label}: ${format(i.value)} (${share}%)`}>
            <span className="truncate">{i.label}</span>
            <span className="h-2.5 overflow-hidden rounded-full bg-surface-2">
              <span
                className="block h-2.5 rounded-full bg-series-1"
                style={{ width: `${Math.max(2, (i.value / max) * 100)}%` }}
              />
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
  /** Tailwind classes for the stroke/fill (series token). */
  stroke: string;
  fill: string;
}

/** Change over time: one y-axis, 2px lines with markers, crosshair + tooltip on hover,
 *  a legend, and a table view. */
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
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const titleId = useId();
  if (points.length === 0) return <p className="text-sm text-muted">No calls in this range.</p>;

  const W = 640;
  const H = 200;
  const pad = { l: 36, r: 12, t: 10, b: 24 };
  const iw = W - pad.l - pad.r;
  const ih = H - pad.t - pad.b;
  const maxY = Math.max(1, ...points.flatMap((p) => series.map((s) => Number(p[s.key]) || 0)));
  const niceMax = niceCeil(maxY);
  const x = (i: number) => pad.l + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
  const y = (v: number) => pad.t + ih - (v / niceMax) * ih;
  const ticks = [0, niceMax / 2, niceMax];
  const labelEvery = Math.max(1, Math.ceil(points.length / 8));
  const active = hover !== null ? points[hover] : undefined;

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-4 text-xs text-muted">
        {series.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-1.5">
            <span className={`inline-block h-0.5 w-4 rounded ${s.fill}`} aria-hidden />
            {s.label}
          </span>
        ))}
        <button type="button" className="ml-auto text-accent hover:underline" onClick={() => setTable((t) => !t)}>
          {table ? "Show chart" : "Show table"}
        </button>
      </div>
      {table ? (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted">
              <th className="py-1 font-medium">Period</th>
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
            className="w-full"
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
            <title id={titleId}>{series.map((s) => s.label).join(" and ")} over time</title>
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="stroke-line" strokeWidth={1} />
                <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" className="fill-muted text-[11px]">
                  {Math.round(t)}
                </text>
              </g>
            ))}
            {points.map((p, i) =>
              // Every Nth label plus the last one, skipping a regular label that would collide with the last.
              (i % labelEvery === 0 && points.length - 1 - i >= labelEvery / 2) || i === points.length - 1 ? (
                <text key={i} x={x(i)} y={H - 6} textAnchor="middle" className="fill-muted text-[11px]">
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
                  className={s.stroke}
                  points={points.map((p, i) => `${x(i)},${y(Number(p[s.key]) || 0)}`).join(" ")}
                />
                {points.map((p, i) => (
                  <circle
                    key={i}
                    cx={x(i)}
                    cy={y(Number(p[s.key]) || 0)}
                    r={hover === i ? 5 : 4}
                    className={`${s.fill} stroke-surface`}
                    strokeWidth={2}
                  />
                ))}
              </g>
            ))}
          </svg>
          {active && hover !== null && (
            <div
              className="pointer-events-none absolute top-0 rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg"
              style={{ left: `${Math.min(75, (x(hover) / W) * 100)}%` }}
            >
              <p className="font-medium">{formatX(String(active[xKey]))}</p>
              {series.map((s) => (
                <p key={s.key} className="flex items-center gap-1.5">
                  <span className={`inline-block h-2 w-2 rounded-full ${s.fill}`} aria-hidden />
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

function niceCeil(v: number): number {
  if (v <= 5) return Math.max(2, Math.ceil(v / 2) * 2);
  const mag = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (v <= m * mag) return m * mag;
  return 10 * mag;
}
