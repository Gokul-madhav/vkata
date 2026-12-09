import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";

import { resetPassword } from "../../api/auth";
import { errorLines } from "../../api/client";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { PASSWORD_HINT, PASSWORD_MIN, tokenFromHash } from "../../auth/links";
import { AuthShell, linkClass } from "./AuthShell";

export function ResetPasswordPage() {
  const { hash } = useLocation();
  const token = tokenFromHash(hash);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const mismatch = confirm.length > 0 && confirm !== password;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!token) return;
    setBusy(true);
    setErrors([]);
    try {
      await resetPassword(token, password);
      setDone(true);
    } catch (err) {
      setErrors(errorLines(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Choose a new password"
      footer={
        <Link to="/login" className={linkClass}>
          Back to sign in
        </Link>
      }
    >
      {!token ? (
        <Alert tone="bad" title="This link is incomplete">
          Open the link from the email again, or{" "}
          <Link to="/forgot-password" className={linkClass}>
            request a new one
          </Link>
          .
        </Alert>
      ) : done ? (
        <Alert tone="ok" title="Password changed">
          You've been signed out on every device.{" "}
          <Link to="/login" className={linkClass}>
            Sign in with your new password
          </Link>
          .
        </Alert>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          <ErrorAlert lines={errors} />
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            hint={PASSWORD_HINT}
          />
          <TextField
            label="Confirm new password"
            type="password"
            autoComplete="new-password"
            required
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            error={mismatch ? "Passwords don't match" : undefined}
          />
          <Button
            type="submit"
            variant="primary"
            disabled={busy || password.length < PASSWORD_MIN || password !== confirm}
          >
            {busy ? "Saving…" : "Change password"}
          </Button>
        </form>
      )}
    </AuthShell>
  );
}
