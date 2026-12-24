/** Sign-in and sign-up with Firebase Authentication (used when the VITE_FIREBASE_* settings are
 * set). Google, phone code, email link, or email + password; then the API swaps Firebase's ID
 * token for a Vakta session. A brand-new account answers one more short form. */
import type { ConfirmationResult, User } from "firebase/auth";
import { KeyRound, Mail, Smartphone } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { ApiError, errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import {
  finishEmailLink,
  firebaseMessage,
  idToken,
  resendFirebaseVerification,
  sendEmailLink,
  sendPhoneCode,
  sendResetEmail,
  signInGoogle,
  signInPassword,
  signUpPassword,
} from "../../auth/firebase";
import { safeNext, withNext } from "../../auth/links";
import { Button, Field, Input, LoadingBlock, Notice, cn } from "../../components/kit";
import { AgreeLine } from "../legal/AgreeLine";
import { AuthShell } from "./AuthPages";
import { useInvitedEmail } from "./invited";

const link = "font-medium text-accent hover:underline";

function messages(err: unknown): string[] {
  const fb = firebaseMessage(err);
  return fb ? [fb] : errorLines(err);
}

type Missing = { missing: string[]; email: string | null; full_name: string | null };

/** Firebase user → Vakta session. Returns the extra details a new account needs, if any. */
function useFinish() {
  const { firebaseSignIn } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  return async (user: User | null, extra = {}): Promise<Missing | "unverified" | null> => {
    try {
      await firebaseSignIn(await idToken(user ?? undefined), extra);
      navigate(safeNext(next), { replace: true });
      return null;
    } catch (err) {
      if (err instanceof ApiError && err.code === "signup_details_needed") return err.details as Missing;
      if (err instanceof ApiError && err.code === "email_unverified_existing") return "unverified";
      throw err;
    }
  };
}

function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" className="size-[18px]" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.2-.1-2.3-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.2-.1-2.3-.4-3.5z" />
    </svg>
  );
}

/** The last step for a new account: who you are and your business. */
function FinishSignUp({ need, onDone }: { need: Missing; onDone: (extra: Record<string, string>) => Promise<void> }) {
  const { t } = useTranslation();
  const [form, setForm] = useState({ full_name: need.full_name ?? "", organization_name: "", email: "" });
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const asks = (k: string) => need.missing.includes(k);
  const ok =
    (!asks("full_name") || form.full_name.trim()) &&
    (!asks("email") || form.email.includes("@")) &&
    (!asks("organization_name") || form.organization_name.trim().length >= 2);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    const extra: Record<string, string> = {};
    if (asks("organization_name")) extra.organization_name = form.organization_name.trim();
    if (form.full_name.trim()) extra.full_name = form.full_name.trim();
    if (asks("email")) extra.email = form.email.trim();
    try {
      await onDone(extra);
    } catch (err) {
      setErrors(messages(err));
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <p className="text-sm text-muted">{need.email ? t("fbauth.finishFor", { email: need.email }) : t("fbauth.finishText")}</p>
      <Notice tone="bad" lines={errors} />
      {(asks("full_name") || need.full_name) && (
        <Field label={t("auth.name")}>
          {(p) => <Input {...p} autoComplete="name" required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />}
        </Field>
      )}
      {asks("email") && (
        <Field label={t("auth.workEmail")} hint={t("fbauth.emailWhy")}>
          {(p) => <Input {...p} type="email" autoComplete="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />}
        </Field>
      )}
      {asks("organization_name") && (
        <Field label={t("org.orgName")} hint={t("auth.orgHint")}>
          {(p) => (
            <Input {...p} autoComplete="organization" required value={form.organization_name} onChange={(e) => setForm({ ...form, organization_name: e.target.value })} />
          )}
        </Field>
      )}
      <Button type="submit" disabled={busy || !ok}>
        {busy ? t("auth.creating") : t("auth.createAccount")}
      </Button>
    </form>
  );
}

function Unverified() {
  const { t } = useTranslation();
  const [sent, setSent] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      <Notice tone="warn" lines={[t("fbauth.unverified")]} />
      <Button
        variant="secondary"
        disabled={sent}
        onClick={() => void resendFirebaseVerification().then(() => setSent(true), () => setSent(true))}
      >
        {sent ? t("fbauth.confirmSent") : t("fbauth.sendConfirm")}
      </Button>
    </div>
  );
}

function PhoneForm({ onUser }: { onUser: (u: User) => Promise<void> }) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement>(null);
  const [phone, setPhone] = useState("+91 ");
  const [code, setCode] = useState("");
  const [pending, setPending] = useState<ConfirmationResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const digits = phone.replace(/[^\d+]/g, "");
  async function send(e: FormEvent) {
    e.preventDefault();
    if (!box.current) return;
    setBusy(true);
    setErrors([]);
    try {
      setPending(await sendPhoneCode(digits, box.current));
    } catch (err) {
      setErrors(messages(err));
    }
    setBusy(false);
  }
  async function verify(e: FormEvent) {
    e.preventDefault();
    if (!pending) return;
    setBusy(true);
    setErrors([]);
    try {
      await onUser((await pending.confirm(code.trim())).user);
    } catch (err) {
      setErrors(messages(err));
      setBusy(false);
    }
  }
  return (
    <>
      <div ref={box} />
      {!pending ? (
        <form onSubmit={send} className="flex flex-col gap-4" noValidate>
          <Notice tone="bad" lines={errors} />
          <Field label={t("fbauth.mobile")} hint={t("fbauth.mobileHint")}>
            {(p) => <Input {...p} type="tel" autoComplete="tel" inputMode="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />}
          </Field>
          <Button type="submit" disabled={busy || digits.length < 11}>
            {busy ? t("fbauth.sending") : t("fbauth.sendCode")}
          </Button>
        </form>
      ) : (
        <form onSubmit={verify} className="flex flex-col gap-4" noValidate>
          <p className="text-sm text-muted">{t("fbauth.codeSent", { phone: digits })}</p>
          <Notice tone="bad" lines={errors} />
          <Field label={t("fbauth.code")}>
            {(p) => (
              <Input
                {...p}
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                required
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              />
            )}
          </Field>
          <Button type="submit" disabled={busy || code.length !== 6}>
            {busy ? t("login.busy") : t("fbauth.verify")}
          </Button>
          <button type="button" className={cn(link, "text-sm")} onClick={() => (setPending(null), setCode(""))}>
            {t("fbauth.changeNumber")}
          </button>
        </form>
      )}
    </>
  );
}

function EmailForm({ register, onUser }: { register: boolean; onUser: (u: User) => Promise<void> }) {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const [email, setEmail] = useState(useInvitedEmail());
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [linkSent, setLinkSent] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      await onUser(register ? await signUpPassword(email.trim(), password) : await signInPassword(email.trim(), password));
    } catch (err) {
      setErrors(messages(err));
      setBusy(false);
    }
  }
  async function emailLink() {
    setBusy(true);
    setErrors([]);
    try {
      await sendEmailLink(email.trim(), params.get("next"));
      setLinkSent(true);
    } catch (err) {
      setErrors(messages(err));
    }
    setBusy(false);
  }
  if (linkSent) return <Notice tone="ok" title={t("auth.checkInbox")} lines={[t("fbauth.linkSent", { email: email.trim() })]} />;
  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <Notice tone="bad" lines={errors} />
      <Field label={t("login.email")}>
        {(p) => <Input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
      </Field>
      <Field label={t("login.password")} hint={register ? t("fbauth.passwordHint") : undefined}>
        {(p) => (
          <Input
            {...p}
            type="password"
            autoComplete={register ? "new-password" : "current-password"}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        )}
      </Field>
      <Button type="submit" disabled={busy || !email.includes("@") || password.length < (register ? 8 : 1)}>
        {busy ? t("login.busy") : register ? t("auth.createAccount") : t("login.submit")}
      </Button>
      <Button type="button" variant="ghost" icon={<Mail className="size-4" aria-hidden />} disabled={busy || !email.includes("@")} onClick={() => void emailLink()}>
        {t("fbauth.emailLink")}
      </Button>
    </form>
  );
}

/** /login and /register when Firebase is on. */
export function FirebaseLoginPage({ register = false }: { register?: boolean }) {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const next = params.get("next");
  const finish = useFinish();
  const [tab, setTab] = useState<"email" | "phone">("email");
  const [user, setUser] = useState<User | null>(null);
  const [need, setNeed] = useState<Missing | null>(null);
  const [unverified, setUnverified] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  async function onUser(u: User) {
    const r = await finish(u);
    setUser(u);
    if (r === "unverified") setUnverified(true);
    else if (r) setNeed(r);
  }
  async function google() {
    setBusy(true);
    setErrors([]);
    try {
      await onUser(await signInGoogle());
    } catch (err) {
      setErrors(messages(err));
    }
    setBusy(false);
  }

  if (need && user) {
    return (
      <AuthShell title={t("fbauth.finishTitle")}>
        <FinishSignUp
          need={need}
          onDone={async (extra) => {
            const r = await finish(user, extra);
            if (r && r !== "unverified") setNeed(r);
          }}
        />
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title={register ? t("auth.registerTitle") : t("login.title")}
      subtitle={register ? t("auth.registerSubtitle") : undefined}
      footer={
        <>
          {!register && (
            <Link className={link} to="/forgot-password">
              {t("login.forgot")}
            </Link>
          )}
          {register ? (
            <span>
              {t("auth.haveAccount")}{" "}
              <Link to={withNext("/login", next)} className={link}>
                {t("login.submit")}
              </Link>
            </span>
          ) : (
            <Link className={link} to={withNext("/register", next)}>
              {t("login.noAccount")}
            </Link>
          )}
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {unverified && <Unverified />}
        <Notice tone="bad" lines={errors} />
        <Button variant="secondary" className="w-full" icon={<GoogleMark />} disabled={busy} onClick={() => void google()}>
          {t("fbauth.google")}
        </Button>
        <div className="flex items-center gap-3 text-xs text-muted" aria-hidden>
          <span className="h-px flex-1 bg-line" />
          {t("fbauth.or")}
          <span className="h-px flex-1 bg-line" />
        </div>
        <div role="tablist" aria-label={t("fbauth.methods")} className="grid grid-cols-2 gap-1 rounded-xl bg-subtle p-1">
          {(
            [
              ["email", <KeyRound key="i" className="size-4" aria-hidden />, t("fbauth.tabEmail")],
              ["phone", <Smartphone key="i" className="size-4" aria-hidden />, t("fbauth.tabPhone")],
            ] as const
          ).map(([key, icon, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
                tab === key ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink",
              )}
            >
              {icon}
              {label}
            </button>
          ))}
        </div>
        {tab === "email" ? <EmailForm register={register} onUser={onUser} /> : <PhoneForm onUser={onUser} />}
        <AgreeLine k="auth.agree" />
      </div>
    </AuthShell>
  );
}

export function FirebaseRegisterPage() {
  return <FirebaseLoginPage register />;
}

/** /forgot-password when Firebase is on: Firebase emails the reset link. */
export function FirebaseForgotPage() {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      await sendResetEmail(email.trim());
      setSent(true);
    } catch (err) {
      // Don't tell anyone whether an account exists.
      if ((err as { code?: string }).code === "auth/user-not-found") setSent(true);
      else setErrors(messages(err));
    }
    setBusy(false);
  }
  return (
    <AuthShell
      title={t("auth.forgotTitle")}
      subtitle={t("auth.forgotSubtitle")}
      footer={
        <Link className={link} to="/login">
          {t("auth.backToSignIn")}
        </Link>
      }
    >
      {sent ? (
        <Notice tone="ok" title={t("auth.checkInbox")} lines={[t("fbauth.resetSent", { email: email.trim() })]} />
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          <Notice tone="bad" lines={errors} />
          <Field label={t("login.email")}>
            {(p) => <Input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <Button type="submit" disabled={busy || !email.includes("@")}>
            {t("auth.sendReset")}
          </Button>
          <p className="text-xs text-muted">{t("fbauth.resetTip")}</p>
        </form>
      )}
    </AuthShell>
  );
}

/** The page an email sign-in link opens. */
export function EmailLinkPage() {
  const { t } = useTranslation();
  const finish = useFinish();
  const [state, setState] = useState<"working" | "need_email" | "bad" | "done">("working");
  const [email, setEmail] = useState("");
  const [user, setUser] = useState<User | null>(null);
  const [need, setNeed] = useState<Missing | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const started = useRef(false);

  async function run(address?: string) {
    setErrors([]);
    try {
      const r = await finishEmailLink(window.location.href, address);
      if (r === "need_email" || r === "not_a_link") {
        setState(r === "need_email" ? "need_email" : "bad");
        return;
      }
      setUser(r);
      const left = await finish(r);
      if (left && left !== "unverified") setNeed(left);
      setState("done");
    } catch (err) {
      setErrors(messages(err));
      setState("bad");
    }
  }
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    // Finishing the sign-in is an outside-world step (Firebase), not derived render state.
    void run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (need && user) {
    return (
      <AuthShell title={t("fbauth.finishTitle")}>
        <FinishSignUp
          need={need}
          onDone={async (extra) => {
            const r = await finish(user, extra);
            if (r && r !== "unverified") setNeed(r);
          }}
        />
      </AuthShell>
    );
  }
  return (
    <AuthShell
      title={t("fbauth.linkTitle")}
      footer={
        <Link className={link} to="/login">
          {t("auth.backToSignIn")}
        </Link>
      }
    >
      {state === "working" || state === "done" ? (
        <LoadingBlock rows={2} />
      ) : state === "need_email" ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void run(email.trim());
          }}
          className="flex flex-col gap-4"
          noValidate
        >
          <p className="text-sm text-muted">{t("fbauth.linkOtherDevice")}</p>
          <Notice tone="bad" lines={errors} />
          <Field label={t("login.email")}>
            {(p) => <Input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <Button type="submit" disabled={!email.includes("@")}>
            {t("login.submit")}
          </Button>
        </form>
      ) : (
        <Notice tone="bad" lines={errors.length ? errors : [t("fbauth.linkBad")]} />
      )}
    </AuthShell>
  );
}
