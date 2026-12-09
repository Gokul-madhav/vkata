import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router";

import { verifyEmail } from "../../api/auth";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { Alert } from "../../components/ui/Alert";
import { tokenFromHash } from "../../auth/links";
import { AuthShell, linkClass } from "./AuthShell";

type State = { kind: "working" } | { kind: "done" } | { kind: "error"; message: string };

export function VerifyEmailPage() {
  const { hash } = useLocation();
  const { status, reload } = useAuth();
  const token = tokenFromHash(hash);
  const [state, setState] = useState<State>({ kind: "working" });

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    verifyEmail(token)
      .then(() => {
        if (!cancelled) setState({ kind: "done" });
      })
      .catch((e: unknown) => {
        if (!cancelled) setState({ kind: "error", message: errorLines(e)[0] ?? "Verification failed" });
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  // Once verified, refresh the signed-in user so the "verify your email" banner disappears.
  useEffect(() => {
    if (state.kind === "done" && status === "authenticated") void reload();
  }, [state.kind, status, reload]);

  const next = status === "authenticated" ? "/" : "/login";
  return (
    <AuthShell title="Email verification">
      {!token ? (
        <Alert tone="bad" title="This link is incomplete">
          Open the link from the email again.
        </Alert>
      ) : state.kind === "working" ? (
        <Alert tone="info">Confirming your email address…</Alert>
      ) : state.kind === "done" ? (
        <Alert tone="ok" title="Email confirmed">
          Thanks!{" "}
          <Link to={next} className={linkClass}>
            Continue
          </Link>
        </Alert>
      ) : (
        <Alert tone="bad" title="We couldn't confirm your email">
          {state.message}. Sign in and choose “Resend email” to get a fresh link.
        </Alert>
      )}
    </AuthShell>
  );
}
