import { AlertTriangle, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, errorLines } from "../../api/client";
import { Button, ButtonLink } from "./Button";
import { cn } from "./cn";
import { ErrorPage, errorKind } from "./ErrorPage";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-control bg-surface-2", className)} />;
}

/** The way on when a plan or its credits stop something: See plans, or the billing page. */
export function PlanLink({ error }: { error: unknown }) {
  const { t } = useTranslation();
  if (!(error instanceof ApiError) || error.status !== 402) return null;
  const limit = error.code.startsWith("plan_limit");
  return (
    <ButtonLink to={limit ? "/billing?tab=plans" : "/billing"} variant="secondary" size="sm" className="mt-2">
      {t(limit ? "billing.seePlans" : "errorPage.billing")}
    </ButtonLink>
  );
}

/** Placeholder while a page loads: keeps the layout still and says "Loading" to screen readers. */
export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  const { t } = useTranslation();
  return (
    <div role="status" className="space-y-3">
      <span className="sr-only">{t("common.loading")}</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-card border border-dashed border-line px-6 py-10 text-center">
      <Inbox className="size-8 text-muted" strokeWidth={1.5} aria-hidden />
      <p className="font-display text-base font-semibold">{title}</p>
      {body && <p className="max-w-sm text-sm text-muted">{body}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** An API error with what went wrong, the request ID (for support) and a retry.
 * `page`: the error is all there is to show, so use the whole-page look (404, 402, 403, 500). */
export function ErrorState({ error, onRetry, page }: { error: unknown; onRetry?: () => void; page?: boolean }) {
  const { t } = useTranslation();
  const requestId = error instanceof ApiError ? error.requestId : null;
  if (page) {
    // A mistyped id in the address is refused as invalid (422): to the user, that page doesn't exist.
    const badAddress = error instanceof ApiError && error.status === 422;
    const kind = badAddress ? "notFound" : (errorKind(error) ?? "server");
    const detail = kind === "payment" || kind === "server" ? errorLines(error).join(" ") : undefined;
    return <ErrorPage kind={kind} detail={detail} requestId={kind === "notFound" ? null : requestId} onRetry={onRetry} />;
  }
  return (
    <div role="alert" className="rounded-card border border-line bg-bad-bg px-5 py-4 text-sm">
      <div className="flex items-center gap-2 font-semibold text-bad">
        <AlertTriangle className="size-4" aria-hidden />
        {t("common.error")}
      </div>
      <ul className="mt-1.5 space-y-0.5 text-ink">
        {errorLines(error).map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {requestId && <p className="mt-1.5 text-xs text-muted">{t("common.requestId", { id: requestId })}</p>}
      <PlanLink error={error} />
      {onRetry && (
        <Button variant="secondary" size="sm" className="mt-3" onClick={onRetry}>
          {t("common.retry")}
        </Button>
      )}
    </div>
  );
}
