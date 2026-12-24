import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";

import { forgotPassword, resetPassword, verifyEmail } from "../../api/auth";
import { errorLines } from "../../api/client";
import { acceptInvitation, createOrg, previewInvitation } from "../../api/orgs";
import { useAuth } from "../../auth/AuthProvider";
import { clearInviteToken, clearVerifyToken, PASSWORD_MIN, safeNext, stashedInviteToken, stashInviteToken, stashVerifyToken, stashedVerifyToken, tokenFromHash, withNext } from "../../auth/links";
import { Button, Field, Input, LoadingBlock, Notice, Select, Wordmark } from "../../components/kit";
import { TIME_ZONES } from "../../lib/timezones";
import { AgreeLine } from "../legal/AgreeLine";
import { useInvitedEmail } from "./invited";

const link = "font-medium text-accent hover:underline";

/** Centred card used by every signed-out screen. */
export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  const { t } = useTranslation();
  useEffect(() => {
    document.title = `${title} · Vakta`;
  }, [title]);
  return (
    <main className="grid min-h-dvh place-items-center bg-bg px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <Link to="/" aria-label="Vakta">
            <Wordmark className="text-5xl" />
          </Link>
          <p className="mt-2 text-sm text-muted">{t("brand.tagline")}</p>
        </div>
        <div className="rounded-card border border-line bg-surface p-6 shadow-card">
          <h1 className="font-display text-xl font-semibold">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
          <div className="mt-5">{children}</div>
        </div>
        {footer && <div className="mt-4 flex flex-col items-center gap-1 text-sm text-muted">{footer}</div>}
      </div>
    </main>
  );
}

export function LoginPage() {
  const { t } = useTranslation();
  const { login } = useAuth();
  const [params] = useSearchParams();
  const next = params.get("next");
  const [email, setEmail] = useState(useInvitedEmail());
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      await login(email, password);
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }
  return (
    <AuthShell
      title={t("login.title")}
      footer={
        <>
          <Link className={link} to="/forgot-password">
            {t("login.forgot")}
          </Link>
          <Link className={link} to={withNext("/register", next)}>
            {t("login.noAccount")}
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <Notice tone="bad" lines={errors} />
        <Field label={t("login.email")}>
          {(p) => <Input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
        </Field>
        <Field label={t("login.password")}>
          {(p) => <Input {...p} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}
        </Field>
        <Button type="submit" className="w-full" disabled={busy || !email || !password}>
          {busy ? t("login.busy") : t("login.submit")}
        </Button>
      </form>
    </AuthShell>
  );
}

type RegisterForm = { full_name: string; email: string; password: string; organization_name: string };

export function RegisterPage() {
  const { t } = useTranslation();
  const { register } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  // Came from an invitation: the account joins that business, it does not get one of its own.
  const invite = next === "/invite" ? stashedInviteToken() : null;
  const [form, setForm] = useState<RegisterForm>({ full_name: "", email: useInvitedEmail(), password: "", organization_name: "" });
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const set = (k: keyof RegisterForm) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const short = form.password.length > 0 && form.password.length < PASSWORD_MIN;
  const complete = form.full_name.trim() && form.email.trim() && form.password.length >= PASSWORD_MIN && (invite || form.organization_name.trim().length >= 2);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      const { organization_name, ...person } = form;
      await register(invite ? { ...person, invite_token: invite } : { ...person, organization_name });
      navigate(safeNext(next), { replace: true });
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }
  return (
    <AuthShell
      title={t("auth.registerTitle")}
      subtitle={invite ? t("auth.inviteSubtitle") : t("auth.registerSubtitle")}
      footer={
        <span>
          {t("auth.haveAccount")}{" "}
          <Link to={withNext("/login", next)} className={link}>
            {t("login.submit")}
          </Link>
        </span>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Notice tone="bad" lines={errors} />
        <Field label={t("auth.name")}>{(p) => <Input {...p} autoComplete="name" required value={form.full_name} onChange={set("full_name")} />}</Field>
        <Field label={t("auth.workEmail")}>{(p) => <Input {...p} type="email" autoComplete="email" required value={form.email} onChange={set("email")} />}</Field>
        <Field
          label={t("login.password")}
          hint={t("auth.passwordHint", { min: PASSWORD_MIN })}
          error={short ? t("auth.moreChars", { count: PASSWORD_MIN - form.password.length }) : undefined}
        >
          {(p) => <Input {...p} type="password" autoComplete="new-password" required value={form.password} onChange={set("password")} />}
        </Field>
        {!invite && (
          <Field label={t("org.orgName")} hint={t("auth.orgHint")}>
            {(p) => <Input {...p} autoComplete="organization" required value={form.organization_name} onChange={set("organization_name")} />}
          </Field>
        )}
        <Button type="submit" disabled={busy || !complete}>
          {busy ? t("auth.creating") : t("auth.createAccount")}
        </Button>
        <AgreeLine k="auth.agree" />
      </form>
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      await forgotPassword(email);
      setSent(true);
    } catch (err) {
      setErrors(errorLines(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthShell
      title={t("auth.forgotTitle")}
      subtitle={t("auth.forgotSubtitle")}
      footer={
        <Link to="/login" className={link}>
          {t("auth.backToSignIn")}
        </Link>
      }
    >
      {sent ? (
        <Notice tone="ok" title={t("auth.checkInbox")} lines={[t("auth.resetSent", { email })]} />
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          <Notice tone="bad" lines={errors} />
          <Field label={t("login.email")}>{(p) => <Input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
          <Button type="submit" disabled={busy || !email}>
            {busy ? t("team.sending") : t("auth.sendReset")}
          </Button>
        </form>
      )}
    </AuthShell>
  );
}

export function ResetPasswordPage() {
  const { t } = useTranslation();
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
      title={t("auth.resetTitle")}
      footer={
        <Link to="/login" className={link}>
          {t("auth.backToSignIn")}
        </Link>
      }
    >
      {!token ? (
        <Notice tone="bad" title={t("auth.incomplete")}>
          <Link to="/forgot-password" className={link}>
            {t("auth.requestNew")}
          </Link>
        </Notice>
      ) : done ? (
        <Notice tone="ok" title={t("auth.passwordChanged")}>
          {t("auth.signedOutEverywhere")}{" "}
          <Link to="/login" className={link}>
            {t("auth.signInNew")}
          </Link>
        </Notice>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          <Notice tone="bad" lines={errors} />
          <Field label={t("auth.newPassword")} hint={t("auth.passwordHint", { min: PASSWORD_MIN })}>
            {(p) => <Input {...p} type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <Field label={t("auth.confirmPassword")} error={mismatch ? t("auth.mismatch") : undefined}>
            {(p) => <Input {...p} type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />}
          </Field>
          <Button type="submit" disabled={busy || password.length < PASSWORD_MIN || password !== confirm}>
            {busy ? t("common.saving") : t("auth.changePassword")}
          </Button>
        </form>
      )}
    </AuthShell>
  );
}

type VerifyState = { kind: "working" } | { kind: "done" } | { kind: "error"; message: string };

export function VerifyEmailPage() {
  const { t } = useTranslation();
  const { hash } = useLocation();
  const { status, reload } = useAuth();
  const navigate = useNavigate();
  // From the email link, or from before the sign-in detour.
  const [token] = useState(() => tokenFromHash(hash) ?? stashedVerifyToken());
  const [state, setState] = useState<VerifyState>({ kind: "working" });
  const signedIn = status === "authenticated";
  useEffect(() => {
    if (!token || !signedIn) return;
    let cancelled = false;
    verifyEmail(token)
      .then(() => {
        if (!cancelled) setState({ kind: "done" });
      })
      .catch((e: unknown) => {
        if (!cancelled) setState({ kind: "error", message: errorLines(e)[0] ?? "" });
      })
      .finally(clearVerifyToken);
    return () => {
      cancelled = true;
    };
  }, [token, signedIn]);
  // Once verified, refresh the signed-in user so the "verify your email" banner disappears.
  useEffect(() => {
    if (state.kind === "done" && status === "authenticated") void reload();
  }, [state.kind, status, reload]);
  return (
    <AuthShell
      title={t("auth.verifyTitle")}
      footer={
        <Link to={status === "authenticated" ? "/" : "/login"} className={link}>
          {status === "authenticated" ? t("notFound.back") : t("auth.backToSignIn")}
        </Link>
      }
    >
      {!token ? (
        <Notice tone="bad" title={t("auth.incomplete")} lines={[t("auth.openAgain")]} />
      ) : status === "anonymous" ? (
        <Notice tone="info" title={t("auth.verifySignIn")} lines={[t("auth.verifyNotYou")]}>
          <Button
            size="sm"
            onClick={() => {
              stashVerifyToken(token);
              navigate(withNext("/login", "/verify-email"));
            }}
          >
            {t("login.submit")}
          </Button>
        </Notice>
      ) : state.kind === "working" ? (
        <Notice tone="info" lines={[t("auth.confirming")]} />
      ) : state.kind === "done" ? (
        <Notice tone="ok" title={t("auth.confirmed")}>
          <Link to={status === "authenticated" ? "/" : "/login"} className={link}>
            {t("common.continue")}
          </Link>
        </Notice>
      ) : (
        <Notice tone="bad" title={t("auth.notConfirmed")} lines={[state.message, t("auth.resendHint")]} />
      )}
    </AuthShell>
  );
}

export function AcceptInvitePage() {
  const { t } = useTranslation();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const { status, me, logout, reload } = useAuth();
  // From the email link, or from before the sign-in detour.
  const token = tokenFromHash(hash) ?? stashedInviteToken();
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const preview = useQuery({ queryKey: ["invitation-preview", token], queryFn: () => previewInvitation(token ?? ""), enabled: token !== null, retry: false });
  async function accept() {
    if (!token) return;
    setBusy(true);
    setErrors([]);
    try {
      const member = await acceptInvitation(token);
      clearInviteToken();
      await reload(member.organization_id);
      navigate("/", { replace: true });
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }
  function detour(path: "/login" | "/register") {
    if (token) stashInviteToken(token);
    navigate(withNext(path, "/invite"), { state: { email: preview.data?.email } });
  }
  const inv = preview.data;
  const wrongAccount = inv && me && me.user.email.toLowerCase() !== inv.email.toLowerCase();
  return (
    <AuthShell
      title={t("auth.joinTitle")}
      footer={
        <Link to={status === "authenticated" ? "/" : "/login"} className={link}>
          {status === "authenticated" ? t("auth.notNow") : t("auth.backToSignIn")}
        </Link>
      }
    >
      {!token ? (
        <Notice tone="bad" title={t("auth.incomplete")} lines={[t("auth.openInviteAgain")]} />
      ) : preview.isPending ? (
        <LoadingBlock rows={2} />
      ) : preview.isError || !inv ? (
        <Notice tone="bad" title={t("auth.inviteNotFound")} lines={[t("auth.inviteNotFoundBody")]} />
      ) : inv.status !== "pending" ? (
        <Notice
          tone="warn"
          title={t("auth.inviteState", { status: t(`team.inviteStatus.${inv.status}`, { defaultValue: inv.status }) })}
          lines={[t("auth.askAgain", { org: inv.organization_name })]}
        />
      ) : (
        <div className="flex flex-col gap-4">
          <p className="text-sm">{t("auth.invited", { org: inv.organization_name, role: t(`roles.${inv.role}`, { defaultValue: inv.role }), email: inv.email })}</p>
          <Notice tone="bad" lines={errors} />
          {status === "authenticated" && !wrongAccount && (
            <Button onClick={() => void accept()} disabled={busy}>
              {busy ? t("auth.joining") : t("auth.join", { org: inv.organization_name })}
            </Button>
          )}
          {status === "authenticated" && wrongAccount && (
            <Notice tone="warn" title={t("auth.wrongAccount")}>
              {t("auth.signedInAs", { email: me.user.email })}{" "}
              <button type="button" className={link} onClick={() => void logout().then(() => detour("/login"))}>
                {t("auth.switchAccount")}
              </button>
            </Notice>
          )}
          {status === "anonymous" && (
            <div className="flex flex-col gap-2">
              <Button onClick={() => detour("/register")}>{t("auth.createAccount")}</Button>
              <Button variant="secondary" onClick={() => detour("/login")}>
                {t("auth.alreadyHave")}
              </Button>
            </div>
          )}
        </div>
      )}
    </AuthShell>
  );
}

/** Create an organization: for users with none, or an additional one (owner). */
export function OnboardingPage() {
  const { t } = useTranslation();
  const { org, reload } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      const created = await createOrg(name, timezone);
      await reload(created.id);
      navigate("/", { replace: true });
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }
  return (
    <AuthShell
      title={org ? t("onboarding.newOrg") : t("onboarding.title")}
      subtitle={org ? t("onboarding.newOrgBody") : t("onboarding.body")}
      footer={
        org && (
          <Link to="/" className={link}>
            {t("common.cancel")}
          </Link>
        )
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Notice tone="bad" lines={errors} />
        <Field label={t("org.orgName")}>{(p) => <Input {...p} required value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label={t("campaignForm.timezone")} hint={t("org.timezoneHint")}>
          {(p) => (
            <Select {...p} value={timezone} onChange={(e) => setTimezone(e.target.value)}>
              {TIME_ZONES.map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button type="submit" disabled={busy || name.trim().length < 2}>
          {busy ? t("auth.creating") : t("onboarding.create")}
        </Button>
      </form>
    </AuthShell>
  );
}
