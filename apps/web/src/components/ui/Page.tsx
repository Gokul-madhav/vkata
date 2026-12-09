import type { HTMLAttributes, ReactNode } from "react";
import { Link } from "react-router";

import { Icon, type IconName } from "./Icon";

/** The standard page frame: every screen starts with this header so titles, back links,
 *  descriptions and actions sit in the same place everywhere. */
export function PageHeader({
  title,
  id,
  description,
  back,
  badges,
  actions,
  meta,
}: {
  title: ReactNode;
  /** id for the h1, so the page section can be aria-labelledby it. */
  id?: string;
  description?: ReactNode;
  back?: { to: string; label: string };
  /** Status badges shown next to the title. */
  badges?: ReactNode;
  /** Buttons on the right (they wrap under the title on small screens). */
  actions?: ReactNode;
  /** A small line under the title (owner, version, dates...). */
  meta?: ReactNode;
}) {
  return (
    <header className="flex flex-col gap-3">
      {back && (
        <Link
          to={back.to}
          className="inline-flex w-fit items-center gap-1 text-sm font-medium text-muted hover:text-ink"
        >
          <Icon name="back" className="size-3.5" />
          {back.label}
        </Link>
      )}
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-[min(100%,18rem)] flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <h1 id={id} className="text-2xl font-semibold tracking-tight break-words">
              {title}
            </h1>
            {badges && <div className="flex flex-wrap items-center gap-1.5">{badges}</div>}
          </div>
          {meta && <div className="mt-1 text-sm text-muted">{meta}</div>}
          {description && <p className="mt-1.5 max-w-3xl text-sm text-muted">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </header>
  );
}

/** A card with a consistent header row (title, description, actions) and a body.
 *  `flush` drops the body padding, for tables and lists that run edge to edge. */
export function Panel({
  title,
  description,
  actions,
  icon,
  flush = false,
  className = "",
  bodyClassName = "",
  children,
  headingLevel = 2,
  ...rest
}: Omit<HTMLAttributes<HTMLElement>, "title"> & {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  icon?: IconName;
  flush?: boolean;
  bodyClassName?: string;
  headingLevel?: 2 | 3;
}) {
  const H = headingLevel === 2 ? "h2" : "h3";
  const hasHeader = title || actions;
  return (
    <section className={`rounded-xl border border-line bg-surface shadow-xs ${className}`} {...rest}>
      {hasHeader && (
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div className="min-w-0 flex-1">
            {title && (
              <H className="flex items-center gap-2 text-[15px] font-semibold">
                {icon && <Icon name={icon} className="size-4 text-muted" />}
                {title}
              </H>
            )}
            {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={`${flush ? "" : "p-5"} ${bodyClassName}`}>{children}</div>
    </section>
  );
}

/** What to show when a list has nothing in it: what it is, and the next step. */
export function EmptyState({
  icon,
  title,
  children,
  action,
  compact = false,
}: {
  icon?: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col items-center text-center ${compact ? "px-4 py-6" : "px-6 py-12"}`}>
      {icon && (
        <span className="mb-3 grid size-10 place-items-center rounded-full bg-surface-2 text-muted">
          <Icon name={icon} className="size-5" />
        </span>
      )}
      <p className="font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-muted">{children}</div>}
      {action && <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

/** Label/value pairs in a responsive grid. */
export function DetailList({
  items,
  columns = 2,
}: {
  items: { label: ReactNode; value: ReactNode; wide?: boolean }[];
  columns?: 1 | 2 | 3;
}) {
  const cols = columns === 1 ? "" : columns === 2 ? "sm:grid-cols-2" : "sm:grid-cols-2 lg:grid-cols-3";
  return (
    <dl className={`grid gap-x-6 gap-y-4 ${cols}`}>
      {items.map((it, i) => (
        <div key={i} className={`min-w-0 ${it.wide ? "sm:col-span-full" : ""}`}>
          <dt className="text-xs font-medium text-muted">{it.label}</dt>
          <dd className="mt-0.5 text-sm break-words">{it.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A light row of filters: equal-width controls that wrap cleanly. */
export function FilterBar({ children, label = "Filters" }: { children: ReactNode; label?: string }) {
  return (
    <div
      role="group"
      aria-label={label}
      className="grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6"
    >
      {children}
    </div>
  );
}
