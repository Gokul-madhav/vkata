import { AlertTriangle, Ban, Check, Circle, Flame } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "./cn";

/** Fixed meanings, identical everywhere (outcome, intent, sentiment, tone, compliance):
 * ok = good/allowed, warn = needs attention, bad = blocked/failed, neutral = no signal,
 * hot = act now (hot lead, live). */
export type Tone = "ok" | "warn" | "bad" | "neutral" | "hot";

const toneClass: Record<Tone, string> = {
  ok: "bg-ok-bg text-ok",
  warn: "bg-warn-bg text-warn",
  bad: "bg-bad-bg text-bad",
  neutral: "bg-neutral-bg text-neutral",
  hot: "bg-hot-bg text-hot",
};

const toneIcon: Record<Tone, ReactNode> = {
  ok: <Check className="size-3.5" strokeWidth={2.5} aria-hidden />,
  warn: <AlertTriangle className="size-3.5" strokeWidth={2.25} aria-hidden />,
  bad: <Ban className="size-3.5" strokeWidth={2.25} aria-hidden />,
  neutral: <Circle className="size-2.5" strokeWidth={3} aria-hidden />,
  hot: <Flame className="size-3.5" strokeWidth={2.25} aria-hidden />,
};

/** A status: always icon + word + colour, never colour alone. */
export function StatusPill({ tone, children, className }: { tone: Tone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap",
        toneClass[tone],
        className,
      )}
    >
      {toneIcon[tone]}
      {children}
    </span>
  );
}

/** A neutral label (draft, role, count). Not a status: use StatusPill for those. */
export function Badge({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border border-line bg-surface-2 px-2 py-0.5 text-xs font-medium text-muted",
        className,
      )}
    >
      {children}
    </span>
  );
}
