import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api/client";
import { PageLoadError } from "../../lib/loadPage";
import { Button, ButtonLink } from "./Button";

export type ErrorKind = "notFound" | "payment" | "forbidden" | "offline" | "load" | "server";

const CODES: Partial<Record<ErrorKind, string>> = { notFound: "404", payment: "402", forbidden: "403", server: "500" };

/** Which error page fits this error. null = a specific problem whose own message says it best. */
// eslint-disable-next-line react-refresh/only-export-components
export function errorKind(error: unknown): ErrorKind | null {
  if (error instanceof PageLoadError) return "load";
  if (!(error instanceof ApiError)) return "server";
  if (error.status === 0) return "offline";
  if (error.status === 402) return "payment";
  if (error.status === 403) return "forbidden";
  if (error.status === 404) return "notFound";
  return error.status >= 500 ? "server" : null;
}

/** A whole-page error (404, 402, 403, 500, no connection): plain words and a way out. */
export function ErrorPage({
  kind,
  detail,
  requestId,
  onRetry,
}: {
  kind: ErrorKind;
  /** The api's own sentence, when it says more than ours (e.g. which plan limit was reached). */
  detail?: string;
  requestId?: string | null;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  const text: Record<ErrorKind, { title: string; body: string }> = {
    notFound: { title: t("notFound.title"), body: t("errorPage.notFoundBody") },
    payment: { title: t("errorPage.paymentTitle"), body: t("errorPage.paymentBody") },
    forbidden: { title: t("errorPage.forbiddenTitle"), body: t("errorPage.forbiddenBody") },
    offline: { title: t("errorPage.offlineTitle"), body: t("errorPage.offlineBody") },
    load: { title: t("errorPage.loadTitle"), body: t("errorPage.loadBody") },
    server: { title: t("common.error"), body: t("errorPage.serverBody") },
  };
  const actions: ReactNode[] = [];
  if (kind === "payment") {
    actions.push(
      <ButtonLink key="billing" to="/billing">
        {t("errorPage.billing")}
      </ButtonLink>,
    );
  } else if (onRetry && kind !== "notFound" && kind !== "forbidden") {
    actions.push(
      <Button key="retry" onClick={onRetry}>
        {t("common.retry")}
      </Button>,
    );
  }
  return (
    <div role={kind === "notFound" ? undefined : "alert"} className="flex flex-col items-center px-4 py-16 text-center">
      {CODES[kind] && (
        <p className="font-display text-7xl font-semibold tracking-tight text-accent" aria-hidden>
          {CODES[kind]}
        </p>
      )}
      <h1 className="mt-4 font-display text-2xl font-semibold">{text[kind].title}</h1>
      <p className="mt-2 max-w-md text-sm text-muted">{detail ?? text[kind].body}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        {actions}
        <ButtonLink to="/" variant="secondary">
          {t("notFound.back")}
        </ButtonLink>
      </div>
      {requestId && <p className="mt-6 text-xs text-muted">{t("common.requestId", { id: requestId })}</p>}
    </div>
  );
}
