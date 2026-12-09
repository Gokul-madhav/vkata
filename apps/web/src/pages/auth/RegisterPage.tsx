import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { PASSWORD_HINT, PASSWORD_MIN, safeNext, withNext } from "../../auth/links";
import { AuthShell, linkClass } from "./AuthShell";

type Form = { full_name: string; email: string; password: string; organization_name: string };

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  const [form, setForm] = useState<Form>({ full_name: "", email: "", password: "", organization_name: "" });
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const set = (k: keyof Form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const short = form.password.length > 0 && form.password.length < PASSWORD_MIN;
  const complete =
    form.full_name.trim() &&
    form.email.trim() &&
    form.password.length >= PASSWORD_MIN &&
    form.organization_name.trim().length >= 2;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      await register(form);
      navigate(safeNext(next), { replace: true });
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Create your account"
      subtitle="You'll own a new organization and can invite your team next."
      footer={
        <>
          Already have an account?{" "}
          <Link to={withNext("/login", next)} className={linkClass}>
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <ErrorAlert lines={errors} title={errors.length > 1 ? "Please fix the following" : undefined} />
        <TextField label="Your name" autoComplete="name" required value={form.full_name} onChange={set("full_name")} />
        <TextField
          label="Work email"
          type="email"
          autoComplete="email"
          required
          value={form.email}
          onChange={set("email")}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          value={form.password}
          onChange={set("password")}
          hint={PASSWORD_HINT}
          error={short ? `${PASSWORD_MIN - form.password.length} more characters needed` : undefined}
        />
        <TextField
          label="Organization name"
          autoComplete="organization"
          required
          value={form.organization_name}
          onChange={set("organization_name")}
          hint="Your company or team. You can rename it later."
        />
        <Button type="submit" variant="primary" disabled={busy || !complete}>
          {busy ? "Creating account…" : "Create account"}
        </Button>
      </form>
    </AuthShell>
  );
}
