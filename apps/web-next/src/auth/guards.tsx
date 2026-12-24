import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation, useSearchParams } from "react-router";

import { atLeast, type Role } from "../api/auth";
import { ButtonLink, EmptyState, ErrorPage, errorKind } from "../components/kit";
import { signedInBefore, useAuth } from "./AuthProvider";
import { safeNext, withNext } from "./links";

function FullPageLoading() {
  const { t } = useTranslation();
  return (
    <div
      className="flex min-h-dvh items-center justify-center text-sm text-muted"
      role="status"
    >
      {t("common.loading")}
    </div>
  );
}

/** Signed-in users only; others go to /login and come back afterwards. */
export function RequireAuth() {
  const { status, loadError } = useAuth();
  const location = useLocation();
  if (status === "loading") return <FullPageLoading />;
  if (status === "anonymous") {
    const bare = location.pathname === "/" && !location.search;
    // The session may be fine: don't ask someone to sign in again because the connection dropped.
    if (loadError && (!bare || signedInBefore()))
      return <ErrorPage kind={errorKind(loadError) ?? "server"} onRetry={() => window.location.reload()} />;
    // A first-time visitor at the bare address sees the landing page, not a login form.
    if (bare) return <Navigate to="/welcome" replace />;
    return (
      <Navigate
        to={withNext("/login", location.pathname + location.search)}
        replace
      />
    );
  }
  return <Outlet />;
}

/** Pages that need an organization. A user with none is sent to onboarding. */
export function RequireOrg() {
  const { org } = useAuth();
  return org ? <Outlet /> : <Navigate to="/onboarding" replace />;
}

/** Pages for making or changing things: people with a lower role read why they can't use them
 * (the api refuses them too). */
export function RequireRole({ minimum }: { minimum: Role }) {
  const { t } = useTranslation();
  const { org } = useAuth();
  if (!org || atLeast(org.role, minimum)) return <Outlet />;
  return (
    <EmptyState
      title={t("access.title")}
      body={t("access.body", { role: t(`roles.${org.role}`), needed: t(`roles.${minimum}`) })}
      action={
        <ButtonLink to="/" variant="secondary">
          {t("access.home")}
        </ButtonLink>
      }
    />
  );
}

/** Sign-in pages: an already signed-in user skips them (to `?next=` when given). */
export function AnonymousOnly() {
  const { status } = useAuth();
  const [params] = useSearchParams();
  if (status === "loading") return <FullPageLoading />;
  return status === "authenticated" ? (
    <Navigate to={safeNext(params.get("next"))} replace />
  ) : (
    <Outlet />
  );
}
