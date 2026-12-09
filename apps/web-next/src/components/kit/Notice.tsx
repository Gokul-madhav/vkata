import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "./cn";

type NoticeTone = "info" | "ok" | "warn" | "bad";

const tones: Record<NoticeTone, { box: string; icon: ReactNode; role?: "alert" | "status" }> = {
  info: { box: "bg-surface-2 text-ink", icon: <Info className="size-4 text-muted" aria-hidden /> },
  ok: { box: "bg-ok-bg", icon: <CheckCircle2 className="size-4 text-ok" aria-hidden />, role: "status" },
  warn: { box: "bg-warn-bg", icon: <AlertTriangle className="size-4 text-warn" aria-hidden /> },
  bad: { box: "bg-bad-bg", icon: <XCircle className="size-4 text-bad" aria-hidden />, role: "alert" },
};

/** An inline message inside a page or form: what happened and, optionally, the details. */
export function Notice({
  tone = "info",
  title,
  lines,
  children,
  className,
}: {
  tone?: NoticeTone;
  title?: ReactNode;
  lines?: string[];
  children?: ReactNode;
  className?: string;
}) {
  if (!title && !children && (!lines || lines.length === 0)) return null;
  const t = tones[tone];
  return (
    <div role={t.role} className={cn("flex gap-2.5 rounded-card border border-line px-4 py-3 text-sm", t.box, className)}>
      <span className="mt-0.5 shrink-0">{t.icon}</span>
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {lines && lines.length > 0 && (
          <ul className={cn("space-y-0.5", title ? "mt-1" : "")}>
            {lines.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        )}
        {children && <div className={cn(title || lines?.length ? "mt-1" : "")}>{children}</div>}
      </div>
    </div>
  );
}

/** Label/value pairs: a grid on wide screens, rows on narrow ones. */
export function DetailList({
  items,
  columns = 2,
  layout = "grid",
}: {
  items: { label: ReactNode; value: ReactNode; wide?: boolean }[];
  columns?: 1 | 2 | 3;
  /** "rows": label left, value right (side panels). */
  layout?: "grid" | "rows";
}) {
  if (layout === "rows") {
    return (
      <dl className="-my-1.5 text-sm">
        {items.map((it, i) => (
          <div key={i} className="flex justify-between gap-4 border-b border-line py-2 last:border-0">
            <dt className="shrink-0 text-muted">{it.label}</dt>
            <dd className="min-w-0 text-right font-medium break-words">{it.value}</dd>
          </div>
        ))}
      </dl>
    );
  }
  const cols = columns === 1 ? "" : columns === 2 ? "sm:grid-cols-2" : "sm:grid-cols-2 lg:grid-cols-3";
  return (
    <dl className={cn("grid gap-x-6 gap-y-4", cols)}>
      {items.map((it, i) => (
        <div key={i} className={cn("min-w-0", it.wide && "sm:col-span-full")}>
          <dt className="text-xs font-medium text-muted">{it.label}</dt>
          <dd className="mt-0.5 text-sm break-words">{it.value}</dd>
        </div>
      ))}
    </dl>
  );
}
