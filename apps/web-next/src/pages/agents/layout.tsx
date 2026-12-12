import type { ReactNode } from "react";

import { cn } from "../../components/kit";

/** The top of each agent tab: what this tab is for, in one plain sentence. */
export function TabIntro({ icon, title, text, children }: { icon: ReactNode; title: string; text: string; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-4 rounded-card border border-accent/20 bg-gradient-to-br from-accent-soft via-surface to-surface p-4 sm:flex-row sm:items-center sm:p-5">
      <div className="flex min-w-0 flex-1 items-start gap-3.5">
        <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent text-accent-ink shadow-card [&_svg]:size-5">
          {icon}
        </span>
        <div className="min-w-0">
          <h2 className="font-display text-lg leading-tight font-semibold sm:text-xl">{title}</h2>
          <p className="mt-1 max-w-3xl text-sm text-muted">{text}</p>
        </div>
      </div>
      {children && <div className="flex shrink-0 flex-wrap gap-2">{children}</div>}
    </div>
  );
}

/** One card of related settings: an icon, a title, a short "why", then the fields. */
export function Section({
  icon,
  title,
  hint,
  action,
  children,
  className,
}: {
  icon?: ReactNode;
  title: string;
  hint?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("flex min-w-0 flex-col rounded-card border border-line bg-surface shadow-card", className)}>
      <header className="flex items-start gap-3 border-b border-line px-4 py-3.5 sm:px-5">
        {icon && (
          <span aria-hidden className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent [&_svg]:size-4">
            {icon}
          </span>
        )}
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold">{title}</h3>
          {hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}
        </div>
        {action}
      </header>
      <div className="flex flex-1 flex-col gap-4 p-4 sm:p-5">{children}</div>
    </section>
  );
}

/** A small "tip" line under a field group. */
export function Tip({ children }: { children: ReactNode }) {
  return <p className="rounded-control border border-dashed border-line bg-surface-2/60 px-3 py-2 text-xs text-muted">{children}</p>;
}
