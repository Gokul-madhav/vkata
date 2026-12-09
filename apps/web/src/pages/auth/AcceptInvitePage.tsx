import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { errorLines } from "../../api/client";
import { acceptInvitation, previewInvitation } from "../../api/orgs";
import { useAuth } from "../../auth/AuthProvider";
import {
  clearInviteToken,
  stashedInviteToken,
  stashInviteToken,
  tokenFromHash,
  withNext,
} from "../../auth/links";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { AuthShell, linkClass } from "./AuthShell";

export function AcceptInvitePage() {
  const { hash } = useLocation();
  const navigate = useNavigate();
  const { status, me, logout, reload } = useAuth();
  // From the email link, or from before the sign-in detour.
  const token = tokenFromHash(hash) ?? stashedInviteToken();
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  const preview = useQuery({
    queryKey: ["invitation-preview", token],
    queryFn: () => previewInvitation(token ?? ""),
    enabled: token !== null,
    retry: false,
  });

  async function accept() {
    if (!token) return;
    setBusy(true);
    setErrors([]);
    try {
      const member = await acceptInvitation(token);
      clearInviteToken();
      await reload(member.organization_id); // switch straight into the org just joined
      navigate("/", { replace: true });
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }

  function detour(path: "/login" | "/register") {
    if (token) stashInviteToken(token);
    navigate(withNext(path, "/invite"));
  }

  const inv = preview.data;
  const wrongAccount =
    inv && me && me.user.email.toLowerCase() !== inv.email.toLowerCase();

  return (
    <AuthShell title="Join an organization">
      {!token ? (
        <Alert tone="bad" title="This link is incomplete">
          Open the invitation link from the email again.
        </Alert>
      ) : preview.isPending ? (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-5 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
        </div>
      ) : preview.isError || !inv ? (
        <Alert tone="bad" title="Invitation not found">
          The link is invalid. Ask the person who invited you to send a new one.
        </Alert>
      ) : inv.status !== "pending" ? (
        <Alert tone="warn" title={`This invitation is ${inv.status}`}>
          Ask an admin of {inv.organization_name} to invite you again.
        </Alert>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="text-sm">
            You're invited to join <strong>{inv.organization_name}</strong> as{" "}
            <strong>{inv.role}</strong>. The invitation was sent to{" "}
            <strong>{inv.email}</strong>.
          </p>
          <ErrorAlert lines={errors} />
          {status === "authenticated" && !wrongAccount && (
            <Button
              variant="primary"
              onClick={() => void accept()}
              disabled={busy}
            >
              {busy ? "Joining…" : `Join ${inv.organization_name}`}
            </Button>
          )}
          {status === "authenticated" && wrongAccount && (
            <Alert tone="warn" title="You're signed in with a different email">
              You're signed in as {me.user.email}.{" "}
              <button
                type="button"
                className={linkClass}
                onClick={() => void logout().then(() => detour("/login"))}
              >
                Switch account
              </button>
            </Alert>
          )}
          {status === "anonymous" && (
            <div className="flex flex-col gap-2">
              <Button variant="primary" onClick={() => detour("/register")}>
                Create an account
              </Button>
              <Button onClick={() => detour("/login")}>
                I already have an account
              </Button>
            </div>
          )}
        </div>
      )}
      {status === "authenticated" && (
        <p className="mt-4 text-center text-sm">
          <Link to="/" className={linkClass}>
            Not now
          </Link>
        </p>
      )}
    </AuthShell>
  );
}
