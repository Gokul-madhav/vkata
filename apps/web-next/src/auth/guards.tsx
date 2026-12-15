import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation, useSearchParams } from "react-router";

import { useAuth } from "./AuthProvider";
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
  const { status } = useAuth();
  const location = useLocation();
  if (status === "loading") return <FullPageLoading />;
  if (status === "anonymous") {
    // A first-time visitor at the bare address sees the landing page, not a login form.
    if (location.pathname === "/" && !location.search) return <Navigate to="/welcome" replace />;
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
