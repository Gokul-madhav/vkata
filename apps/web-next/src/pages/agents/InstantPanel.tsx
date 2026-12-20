import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  Check,
  Copy,
  ExternalLink,
  Globe,
  KeyRound,
  Link2,
  Loader2,
  ImageIcon,
  Palette,
  PhoneOutgoing,
  RefreshCw,
  Send,
  Sparkles,
  Users,
  Wand2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { API_BASE_URL, errorLines } from "../../api/client";
import { listNumbers } from "../../api/compliance";
import {
  buildLeadPage,
  callLeadNow,
  editLeadPage,
  getInstant,
  listLeads,
  rotateIntakeKey,
  sendTestLead,
  setInstantLive,
  updateInstant,
  type AfterHours,
  type InstantSetup,
  type InstantUpdate,
  type Lead,
  type LeadPage,
  type LeadStatus,
  type PageBrief,
} from "../../api/instant";
import {
  Button,
  Checkbox,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  Select,
  StatusPill,
  Switch,
  Textarea,
  cn,
  useToast,
  type Tone,
} from "../../components/kit";
import { dateTime } from "../../lib/format";
import { Section, TabIntro, Tip } from "./layout";
import { BriefWizard, LookAndForm } from "./PageBrief";
import { MediaPicker } from "./PageMedia";
import { ShareKit } from "./ShareKit";

const DAYS = [0, 1, 2, 3, 4, 5, 6] as const;
const STATUS_TONE: Record<LeadStatus, Tone> = {
  scheduled: "ok",
  held: "warn",
  skipped: "neutral",
  waiting: "warn",
  duplicate: "neutral",
};

function hash(text: string): string {
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}

function CopyField({ label, value }: { label: string; value: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  return (
    <Field label={label}>
      {(p) => (
        <div className="flex gap-2">
          <Input {...p} readOnly value={value} className="font-mono text-[13px]" onFocus={(e) => e.target.select()} />
          <Button
            variant="secondary"
            icon={<Copy className="size-4" aria-hidden />}
            onClick={() => {
              void navigator.clipboard.writeText(value).then(() => toast(t("instant.copied"), "ok"));
            }}
          >
            {t("instant.copy")}
          </Button>
        </div>
      )}
    </Field>
  );
}

function Choice({
  on,
  icon,
  title,
  text,
  badge,
  onPick,
  disabled,
}: {
  on: boolean;
  icon: ReactNode;
  title: string;
  text: string;
  badge?: string;
  onPick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      disabled={disabled}
      onClick={onPick}
      className={cn(
        "flex flex-1 items-start gap-3 rounded-2xl border p-4 text-left transition-all disabled:cursor-not-allowed disabled:opacity-60",
        on ? "border-accent bg-accent-soft shadow-[0_0_0_3px_color-mix(in_oklab,var(--vk-accent)_12%,transparent)]" : "border-line bg-surface hover:border-accent/50",
      )}
    >
      <span className={cn("grid size-10 shrink-0 place-items-center rounded-xl [&_svg]:size-5", on ? "bg-accent text-accent-ink" : "bg-surface-2 text-muted")}>
        {icon}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-2 font-semibold">
          {title}
          {badge && <span className="rounded-full bg-ink px-2 py-0.5 text-[11px] font-semibold text-bg">{badge}</span>}
        </span>
        <span className="mt-1 block text-[13px] text-muted">{text}</span>
      </span>
      {on && <Check className="size-5 shrink-0 text-accent" aria-hidden />}
    </button>
  );
}

function PagePart({ setup, agentId, canEdit }: { setup: InstantSetup; agentId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [change, setChange] = useState("");
  const [rebuilding, setRebuilding] = useState(false);
  const [confirmRebuild, setConfirmRebuild] = useState<PageBrief | null>(null);
  const done = (s: InstantSetup) => qc.setQueryData(["instant", agentId], s);
  const build = useMutation({
    mutationFn: (brief: PageBrief) => buildLeadPage(agentId, brief),
    onSuccess: (s) => {
      done(s);
      setRebuilding(false);
      void qc.invalidateQueries({ queryKey: ["billing"] });
      toast(t("instant.page.built", { n: s.page_credits }), "ok");
    },
  });
  const edit = useMutation({
    mutationFn: () => editLeadPage(agentId, change),
    onSuccess: (s) => {
      done(s);
      setChange("");
      toast(t("instant.page.edited"), "ok");
    },
  });
  const look = useMutation({
    mutationFn: (page: LeadPage) => updateInstant(agentId, { page }),
    onSuccess: (s) => {
      done(s);
      toast(t("pagebrief.lookSaved"), "ok");
    },
  });
  // A new URL whenever the content changes, so the preview reloads after an edit.
  // Shown from the api directly: the public (tunnel) address may put a warning page first.
  const slug = setup.page_url.slice(setup.page_url.lastIndexOf("/p/") + 3);
  const preview = `${API_BASE_URL}/p/${slug}?v=${hash(JSON.stringify([setup.page, setup.media]))}`;

  if (!setup.page || rebuilding) {
    return (
      <div className="flex flex-col gap-4">
        <BriefWizard
          start={setup.page?.brief ?? { business_name: setup.business_name }}
          setup={setup}
          agentId={agentId}
          credits={setup.page_credits}
          busy={build.isPending}
          disabled={!canEdit}
          onBuild={(b) => (setup.page ? setConfirmRebuild(b) : build.mutate(b))}
          footer={
            rebuilding ? (
              <Button variant="ghost" className="ml-auto" disabled={build.isPending} onClick={() => setRebuilding(false)}>
                {t("common.cancel")}
              </Button>
            ) : undefined
          }
        />
        <Tip>{t("instant.page.emptyText")}</Tip>
        <Notice tone="bad" lines={build.isError ? errorLines(build.error) : []} />
        <ConfirmDialog
          open={confirmRebuild !== null}
          onClose={() => setConfirmRebuild(null)}
          title={t("instant.page.rebuildTitle")}
          confirmLabel={t("instant.page.rebuild", { n: setup.page_credits })}
          onConfirm={() => {
            if (confirmRebuild) build.mutate(confirmRebuild);
            setConfirmRebuild(null);
          }}
        >
          {t("instant.page.rebuildBody", { n: setup.page_credits })}
        </ConfirmDialog>
      </div>
    );
  }
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[3fr_2fr]">
      <div className="overflow-hidden rounded-2xl border border-line bg-surface-2 shadow-card xl:sticky xl:top-4">
        <div className="flex items-center gap-2 border-b border-line bg-surface px-3 py-2">
          <span aria-hidden className="flex gap-1">
            <span className="size-2.5 rounded-full bg-line" />
            <span className="size-2.5 rounded-full bg-line" />
            <span className="size-2.5 rounded-full bg-line" />
          </span>
          <span className="min-w-0 flex-1 truncate rounded-full bg-surface-2 px-3 py-1 font-mono text-xs text-muted">{setup.page_url}</span>
          <a href={setup.page_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            {t("instant.page.open")}
            <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </div>
        <iframe title={t("instant.page.preview")} src={preview} className="h-[640px] w-full bg-white" sandbox="allow-forms" />
      </div>
      <div className="flex flex-col gap-4">
        <CopyField label={t("instant.page.link")} value={setup.page_url} />
        <ShareKit url={setup.page_url} business={setup.page.business_name} />
        <div className="rounded-2xl border border-line p-4">
          <p className="flex items-center gap-2 font-semibold">
            <Wand2 className="size-4 text-accent" aria-hidden />
            {t("instant.page.editTitle")}
          </p>
          <p className="mt-1 text-[13px] text-muted">{t("instant.page.editHint")}</p>
          <Textarea
            aria-label={t("instant.page.editTitle")}
            className="mt-3"
            value={change}
            maxLength={1500}
            disabled={!canEdit}
            placeholder={t("instant.page.editPlaceholder")}
            onChange={(e) => setChange(e.target.value)}
          />
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              disabled={!canEdit || change.trim().length < 3 || edit.isPending}
              icon={edit.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Sparkles className="size-4" aria-hidden />}
              onClick={() => edit.mutate()}
            >
              {edit.isPending ? t("instant.page.editing") : t("instant.page.apply")}
            </Button>
            <Button variant="ghost" disabled={!canEdit || build.isPending} icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => setRebuilding(true)}>
              {t("instant.page.rebuild", { n: setup.page_credits })}
            </Button>
          </div>
          <Notice tone="bad" className="mt-3" lines={edit.isError ? errorLines(edit.error) : []} />
        </div>
        <div className="rounded-2xl border border-line p-4">
          <p className="flex items-center gap-2 font-semibold">
            <ImageIcon className="size-4 text-accent" aria-hidden />
            {t("pagemedia.title")}
          </p>
          <p className="mt-1 mb-3 text-[13px] text-muted">{t("pagemedia.cardHint")}</p>
          <MediaPicker setup={setup} agentId={agentId} disabled={!canEdit} />
        </div>
        <div className="rounded-2xl border border-line p-4">
          <p className="flex items-center gap-2 font-semibold">
            <Palette className="size-4 text-accent" aria-hidden />
            {t("pagebrief.lookFormTitle")}
          </p>
          <p className="mt-1 mb-3 text-[13px] text-muted">{t("pagebrief.lookFormHint")}</p>
          <LookAndForm key={hash(JSON.stringify(setup.page))} page={setup.page} busy={look.isPending} disabled={!canEdit} onSave={(p) => look.mutate(p)} />
          <Notice tone="bad" className="mt-3" lines={look.isError ? errorLines(look.error) : []} />
        </div>
      </div>
    </div>
  );
}

function OwnSitePart({ setup, agentId, canEdit }: { setup: InstantSetup; agentId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const rotate = useMutation({
    mutationFn: () => rotateIntakeKey(agentId),
    onSuccess: (s) => qc.setQueryData(["instant", agentId], s),
  });
  const snippet = `<form method="post" action="${setup.intake_url}">
  <input name="name" placeholder="Your name">
  <input name="phone" type="tel" required placeholder="Mobile number">
  <label><input type="checkbox" name="consent" value="yes" required>
    ${setup.consent_text}</label>
  <button>Call me</button>
</form>`;
  const curl = `curl -X POST ${setup.intake_url} \\
  -H "Content-Type: application/json" \\
  -d '{"name":"Ravi","phone":"9876543210","consent":true}'`;
  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-3 rounded-2xl border border-line p-4">
          <p className="flex items-center gap-2 font-semibold">
            <Link2 className="size-4 text-accent" aria-hidden />
            {t("instant.own.linkTitle")}
          </p>
          <p className="text-[13px] text-muted">{t("instant.own.linkText")}</p>
          <CopyField label={t("instant.own.formLink")} value={setup.page_url} />
        </div>
        <div className="flex flex-col gap-3 rounded-2xl border border-line p-4">
          <p className="flex items-center gap-2 font-semibold">
            <KeyRound className="size-4 text-accent" aria-hidden />
            {t("instant.own.hookTitle")}
          </p>
          <p className="text-[13px] text-muted">{t("instant.own.hookText")}</p>
          <CopyField label={t("instant.own.hookUrl")} value={setup.intake_url} />
          <div>
            <Button variant="ghost" size="sm" disabled={!canEdit || rotate.isPending} icon={<RefreshCw className="size-4" aria-hidden />} onClick={() => setConfirm(true)}>
              {t("instant.own.rotate")}
            </Button>
          </div>
        </div>
      </div>
      <details className="rounded-2xl border border-line p-4 [&_summary]:cursor-pointer">
        <summary className="font-semibold">{t("instant.own.devTitle")}</summary>
        <p className="mt-2 text-[13px] text-muted">{t("instant.own.devText")}</p>
        <p className="mt-3 text-[13px] font-medium">{t("instant.own.html")}</p>
        <pre className="mt-1 overflow-x-auto rounded-control bg-surface-2 p-3 font-mono text-xs">{snippet}</pre>
        <p className="mt-3 text-[13px] font-medium">{t("instant.own.api")}</p>
        <pre className="mt-1 overflow-x-auto rounded-control bg-surface-2 p-3 font-mono text-xs">{curl}</pre>
        <p className="mt-3 text-[13px] text-muted">{t("instant.own.fields")}</p>
      </details>
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        title={t("instant.own.rotateTitle")}
        confirmLabel={t("instant.own.rotate")}
        danger
        onConfirm={() => {
          setConfirm(false);
          rotate.mutate();
        }}
      >
        {t("instant.own.rotateBody")}
      </ConfirmDialog>
    </div>
  );
}

function RulesPart({ setup, agentId, canEdit }: { setup: InstantSetup; agentId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const [form, setForm] = useState<InstantUpdate>({});
  const v = { ...setup, ...form };
  const set = (patch: InstantUpdate) => setForm((f) => ({ ...f, ...patch }));
  const dirty = Object.keys(form).length > 0;
  const save = useMutation({
    mutationFn: () => updateInstant(agentId, form),
    onSuccess: (s) => {
      qc.setQueryData(["instant", agentId], s);
      setForm({});
      toast(t("instant.rules.saved"), "ok");
    },
  });
  const minutes = Math.round(v.delay_s / 60);
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Field label={t("instant.rules.wait")} hint={t("instant.rules.waitHint")}>
          {(p) => (
            <Input
              {...p}
              type="number"
              min={0}
              max={1440}
              value={minutes}
              disabled={!canEdit}
              onChange={(e) => set({ delay_s: Math.max(0, Math.min(1440, Number(e.target.value) || 0)) * 60 })}
            />
          )}
        </Field>
        <Field label={t("instant.rules.number")}>
          {(p) => (
            <Select {...p} value={v.phone_number_id ?? ""} disabled={!canEdit} onChange={(e) => set({ phone_number_id: e.target.value || null })}>
              <option value="">{t("instant.rules.pickNumber")}</option>
              {(numbers.data ?? []).map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label ? `${n.label} · ${n.e164}` : n.e164}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("instant.rules.after")} hint={t("instant.rules.afterHint")}>
          {(p) => (
            <Select {...p} value={v.after_hours} disabled={!canEdit} onChange={(e) => set({ after_hours: e.target.value as AfterHours })}>
              <option value="call_later">{t("instant.rules.callLater")}</option>
              <option value="hold">{t("instant.rules.hold")}</option>
              <option value="skip">{t("instant.rules.skip")}</option>
            </Select>
          )}
        </Field>
        <Field label={t("instant.rules.from")}>
          {(p) => <Input {...p} type="time" value={v.window_start} disabled={!canEdit} onChange={(e) => set({ window_start: e.target.value })} />}
        </Field>
        <Field label={t("instant.rules.to")}>
          {(p) => <Input {...p} type="time" value={v.window_end} disabled={!canEdit} onChange={(e) => set({ window_end: e.target.value })} />}
        </Field>
        <Field label={t("instant.rules.attempts")} hint={t("instant.rules.attemptsHint")}>
          {(p) => (
            <Select {...p} value={String(v.max_attempts)} disabled={!canEdit} onChange={(e) => set({ max_attempts: Number(e.target.value) })}>
              {[1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-medium">{t("instant.rules.days")}</legend>
        <div className="flex flex-wrap gap-2">
          {DAYS.map((d) => {
            const on = v.weekdays.includes(d);
            return (
              <label
                key={d}
                className={cn(
                  "cursor-pointer rounded-full border px-3.5 py-1.5 text-sm has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40",
                  on ? "border-accent bg-accent-soft font-medium" : "border-line",
                )}
              >
                <input
                  type="checkbox"
                  className="sr-only"
                  checked={on}
                  disabled={!canEdit || (on && v.weekdays.length === 1)}
                  onChange={() => set({ weekdays: on ? v.weekdays.filter((x) => x !== d) : [...v.weekdays, d].sort() })}
                />
                {t(`instant.days.${d}`)}
              </label>
            );
          })}
        </div>
      </fieldset>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label={t("instant.rules.business")}>
          {(p) => <Input {...p} value={v.business_name} maxLength={80} disabled={!canEdit} onChange={(e) => set({ business_name: e.target.value })} />}
        </Field>
        <Field label={t("instant.rules.consent")} hint={t("instant.rules.consentHint")}>
          {(p) => <Textarea {...p} value={v.consent_text} maxLength={400} disabled={!canEdit} onChange={(e) => set({ consent_text: e.target.value })} />}
        </Field>
      </div>
      {canEdit && (
        <div className="flex items-center gap-3">
          <Button disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? t("common.saving") : t("instant.rules.save")}
          </Button>
          {dirty && (
            <Button variant="ghost" onClick={() => setForm({})}>
              {t("instant.rules.undo")}
            </Button>
          )}
        </div>
      )}
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
    </div>
  );
}

function TestLead({ agentId, live }: { agentId: string; live: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [consent, setConsent] = useState(false);
  const send = useMutation({
    mutationFn: () => sendTestLead(agentId, { name, phone, consent }),
    onSuccess: async (lead) => {
      await qc.invalidateQueries({ queryKey: ["instant-leads", agentId] });
      toast(t(`instant.status.${lead.status}`), lead.status === "scheduled" ? "ok" : "bad");
    },
  });
  return (
    <div className="flex flex-col gap-3">
      {!live && <Tip>{t("instant.test.notLive")}</Tip>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("instant.test.name")}>{(p) => <Input {...p} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label={t("instant.test.phone")}>
          {(p) => <Input {...p} type="tel" value={phone} maxLength={20} placeholder="98765 43210" onChange={(e) => setPhone(e.target.value)} />}
        </Field>
      </div>
      <Checkbox label={t("instant.test.consent")} checked={consent} onChange={(e) => setConsent(e.target.checked)} />
      <div>
        <Button
          variant="secondary"
          disabled={!phone.trim() || !consent || send.isPending}
          icon={<Send className="size-4" aria-hidden />}
          onClick={() => send.mutate()}
        >
          {t("instant.test.send")}
        </Button>
      </div>
      <Notice tone="bad" lines={send.isError ? errorLines(send.error) : []} />
    </div>
  );
}

function CallNow({ agentId, lead, live }: { agentId: string; lead: Lead; live: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const call = useMutation({
    mutationFn: () => callLeadNow(agentId, lead.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["instant-leads", agentId] });
      toast(t("instant.leads.called"), "ok");
    },
    onError: (e) => toast(errorLines(e)[0] ?? t("instant.leads.callFailed"), "bad"),
  });
  return (
    <>
      <Button
        size="sm"
        variant="secondary"
        className="mt-1.5"
        disabled={call.isPending || !live}
        title={live ? undefined : t("instant.leads.callNowOff")}
        icon={<PhoneOutgoing className="size-3.5" aria-hidden />}
        onClick={() => call.mutate()}
      >
        {t("instant.leads.callNow")}
      </Button>
      {!live && <p className="mt-1 max-w-56 text-xs text-muted">{t("instant.leads.callNowOff")}</p>}
    </>
  );
}

const CALLABLE = new Set<LeadStatus>(["held", "waiting", "skipped"]);

function Leads({ agentId, canEdit, live }: { agentId: string; canEdit: boolean; live: boolean }) {
  const { t } = useTranslation();
  const leads = useQuery({ queryKey: ["instant-leads", agentId], queryFn: () => listLeads(agentId), refetchInterval: 15_000 });
  if (leads.isPending) return <LoadingBlock rows={3} />;
  if (leads.isError) return <ErrorState error={leads.error} onRetry={() => void leads.refetch()} />;
  if (leads.data.length === 0) return <EmptyState title={t("instant.leads.emptyTitle")} body={t("instant.leads.emptyText")} />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line text-left text-xs text-muted">
            <th className="py-2 pr-3 font-medium">{t("instant.leads.when")}</th>
            <th className="py-2 pr-3 font-medium">{t("instant.leads.who")}</th>
            <th className="py-2 pr-3 font-medium">{t("instant.leads.from")}</th>
            <th className="py-2 pr-3 font-medium">{t("instant.leads.status")}</th>
            <th className="py-2 pr-3 font-medium">{t("instant.leads.call")}</th>
          </tr>
        </thead>
        <tbody>
          {leads.data.map((l: Lead) => (
            <tr key={l.id} className="border-b border-line/70 align-top last:border-0">
              <td className="py-2.5 pr-3 whitespace-nowrap text-muted">{dateTime(l.created_at)}</td>
              <td className="py-2.5 pr-3">
                <div className="font-medium">{l.name || t("instant.leads.noName")}</div>
                <div className="font-mono text-xs text-muted">{l.phone_e164}</div>
                {Object.keys(l.fields).length > 0 && (
                  <div className="mt-1 text-xs text-muted">
                    {Object.entries(l.fields)
                      .map(([k, val]) => `${k}: ${val}`)
                      .join(" · ")}
                  </div>
                )}
              </td>
              <td className="py-2.5 pr-3">{t(`instant.source.${l.source}`)}</td>
              <td className="py-2.5 pr-3">
                {l.call_status === "failed" || l.call_status === "blocked_compliance" ? (
                  <StatusPill tone="bad">{t("instant.leads.notCalled")}</StatusPill>
                ) : (
                  <StatusPill tone={STATUS_TONE[l.status]}>{t(`instant.status.${l.status}`)}</StatusPill>
                )}
                {l.reason && <div className="mt-1 max-w-56 text-xs text-muted">{l.reason}</div>}
              </td>
              <td className="py-2.5 pr-3 text-xs">
                {l.call_id ? (
                  <Link to={`/calls/${l.call_id}`} className="text-accent hover:underline">
                    {l.call_status ? t("instant.leads.callStatus", { status: l.call_status }) : t("instant.leads.open")}
                  </Link>
                ) : canEdit && CALLABLE.has(l.status) && l.phone_e164 ? (
                  <CallNow agentId={agentId} lead={l} live={live} />
                ) : (
                  <span className="text-muted">—</span>
                )}
                {l.call_at && l.call_status === "queued" && <div className="mt-0.5 text-muted">{t("instant.leads.at", { time: dateTime(l.call_at) })}</div>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Agent page tab: lead page or own-site link, calling rules, go-live switch, leads. */
export function InstantPanel({ agentId, canEdit }: { agentId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const setup = useQuery({ queryKey: ["instant", agentId], queryFn: () => getInstant(agentId), enabled: canEdit });
  const pick = useMutation({
    mutationFn: (source_mode: "page" | "own_site") => updateInstant(agentId, { source_mode }),
    onSuccess: (s) => qc.setQueryData(["instant", agentId], s),
  });
  const live = useMutation({
    mutationFn: (on: boolean) => setInstantLive(agentId, on),
    onSuccess: (s) => qc.setQueryData(["instant", agentId], s),
  });

  const intro = <TabIntro icon={<PhoneOutgoing />} title={t("instant.title")} text={t("instant.intro")} />;
  if (!canEdit) {
    return (
      <>
        {intro}
        <Section icon={<Users />} title={t("instant.leads.title")}>
          <Leads agentId={agentId} canEdit={canEdit} live={false} />
        </Section>
      </>
    );
  }
  if (setup.isPending) return <LoadingBlock rows={5} />;
  if (setup.isError) return <ErrorState error={setup.error} onRetry={() => void setup.refetch()} />;
  const s = setup.data;
  const ready = s.blockers.length === 0;
  const mins = Math.round(s.delay_s / 60);

  return (
    <div className="flex flex-col gap-5">
      {intro}
      <div
        className={cn(
          "flex flex-col gap-3 rounded-card border p-4 sm:flex-row sm:items-center sm:p-5",
          s.live ? "border-ok/30 bg-ok-bg/40" : "border-line bg-surface",
        )}
      >
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 font-semibold">
            <span aria-hidden className={cn("size-2.5 rounded-full", s.live ? "bg-ok" : "bg-line")} />
            {s.live ? t("instant.liveOn", { n: mins }) : t("instant.liveOff")}
          </p>
          {!ready && (
            <ul className="mt-2 flex flex-col gap-1 text-[13px] text-muted">
              {s.blockers.map((b) => (
                <li key={b.code} className="flex items-start gap-1.5">
                  <span aria-hidden>•</span>
                  {b.code === "agent_not_published" ? t("instant.blockers.publish") : b.message}
                </li>
              ))}
            </ul>
          )}
        </div>
        <Switch label={t("instant.goLive")} checked={s.live} disabled={live.isPending || (!s.live && !ready)} onChange={(on) => live.mutate(on)} />
      </div>
      <Notice tone="bad" lines={live.isError ? errorLines(live.error) : []} />

      <Section icon={<Globe />} title={t("instant.source.title")} hint={t("instant.source.hint")}>
        <div className="flex flex-col gap-3 md:flex-row">
          <Choice
            on={s.source_mode === "page"}
            icon={<Sparkles />}
            title={t("instant.source.pageTitle")}
            text={t("instant.source.pageText")}
            badge={s.page ? undefined : t("instant.credits", { n: s.page_credits })}
            disabled={pick.isPending}
            onPick={() => pick.mutate("page")}
          />
          <Choice
            on={s.source_mode === "own_site"}
            icon={<Link2 />}
            title={t("instant.source.ownTitle")}
            text={t("instant.source.ownText")}
            disabled={pick.isPending}
            onPick={() => pick.mutate("own_site")}
          />
        </div>
        <Notice tone="bad" lines={pick.isError ? errorLines(pick.error) : []} />
        {s.source_mode === "page" && <PagePart setup={s} agentId={agentId} canEdit={canEdit} />}
        {s.source_mode === "own_site" && <OwnSitePart setup={s} agentId={agentId} canEdit={canEdit} />}
      </Section>

      <Section icon={<CalendarClock />} title={t("instant.rules.title")} hint={t("instant.rules.hint")}>
        <RulesPart key={`${s.phone_number_id}-${s.delay_s}-${s.after_hours}-${s.window_start}-${s.window_end}-${s.weekdays.join("")}`} setup={s} agentId={agentId} canEdit={canEdit} />
      </Section>

      <div className="grid items-start gap-5 xl:grid-cols-[2fr_3fr]">
        <Section icon={<Send />} title={t("instant.test.title")} hint={t("instant.test.hint")}>
          <TestLead agentId={agentId} live={s.live} />
        </Section>
        <Section icon={<Users />} title={t("instant.leads.title")}>
          <Leads agentId={agentId} canEdit={canEdit} live={s.live} />
        </Section>
      </div>
    </div>
  );
}
