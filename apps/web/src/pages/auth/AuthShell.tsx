import type { ReactNode } from "react";
import { Link } from "react-router";

/** Centered card used by every signed-out screen. */
export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-[radial-gradient(ellipse_at_top,var(--color-surface-2),transparent_60%)] px-4 py-10">
      <Link to="/" className="mb-8 flex items-center gap-2.5">
        <span className="grid size-9 place-items-center rounded-xl bg-accent text-base font-bold text-accent-ink shadow-sm">
          v
        </span>
        <span className="text-xl font-semibold tracking-tight">vkata</span>
      </Link>
      <div className="w-full max-w-sm rounded-2xl border border-line bg-surface p-7 shadow-lg shadow-black/5">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
        <div className="mt-6">{children}</div>
      </div>
      {footer && <div className="mt-5 text-sm text-muted">{footer}</div>}
      <p className="mt-8 text-xs text-muted">AI voice agents that call in English, Hindi and Telugu.</p>
    </div>
  );
}

export const linkClass = "font-medium text-accent hover:underline";
