import { useRouteError } from "react-router";

import { ErrorPage, errorKind } from "../components/kit";

/** Shown by the router when a screen fails to load or crashes, in place of its raw error text.
 * The technical error goes to the browser console only. */
export function RouteErrorPage() {
  const error = useRouteError();
  return <ErrorPage kind={errorKind(error) ?? "server"} onRetry={() => window.location.reload()} />;
}
