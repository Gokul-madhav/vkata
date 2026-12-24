import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck, Check, ChevronRight, Clock, PhoneOff, Plus, ShieldCheck, TriangleAlert } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  createNumber,
  getProfile,
  getReference,
  listNumbers,
  putProfile,
  removeNumber,
  updateNumber,
  type ComplianceProfile,
  type ComplianceReference,
  type HeaderStatus,
  type KycStatus,
  type PhoneNumber,
} from "../../api/compliance";
import { addSuppression, eraseByPhone, listSuppressions, removeSuppression } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  Checkbox,
  cn,
  ConfirmDialog,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  SearchBox,
  Select,
  StatusPill,
  Switch,
  useToast,
  type Tone,
} from "../../components/kit";
import { clockTime, dateOnly, dateTime } from "../../lib/format";
import { needsDlt, numberProblems, stepsLeft } from "../../lib/readiness";

const spoken = (w: { start: string; end: string }) => ({ start: clockTime(w.start), end: clockTime(w.end) });
const hhmm = (v: string | null | undefined) => (v ? v.slice(0, 5) : "");
const orNull = (s: string | null | undefined) => (s?.trim() ? s.trim() : null);
const KYC: KycStatus[] = ["not_started", "submitted", "approved", "rejected"];

// ---- building blocks: a list you read; one row opens at a time ----

function Block({ title, hint, action, children }: { title: string; hint?: string; action?: ReactNode; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <div className="mb-2 flex items-end justify-between gap-4">
        <div className="min-w-0">
          <h2 id={id} className="text-xl font-semibold">
            {title}
          </h2>
          {hint && <p className="mt-1 max-w-[68ch] text-sm text-muted">{hint}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function Row({
  title,
  line,
  extra,
  status,
  open,
  onToggle,
  children,
}: {
  title: ReactNode;
  line?: ReactNode;
  /** What is missing, shown under the line. */
  extra?: ReactNode;
  status?: ReactNode;
  open: boolean;
  /** Not given: the row can only be read. */
  onToggle?: () => void;
  children?: ReactNode;
}) {
  const body = (
    <>
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{title}</span>
        {line && <span className="mt-0.5 block text-sm text-muted">{line}</span>}
        {extra}
      </span>
      {status && <span className="shrink-0">{status}</span>}
      {onToggle && <ChevronRight className={cn("mt-0.5 size-4 shrink-0 text-muted transition-transform", open && "rotate-90")} aria-hidden />}
    </>
  );
  const row = "-mx-3 flex w-[calc(100%+1.5rem)] items-start gap-3 rounded-card px-3 py-3.5 text-left";
  return (
    <li>
      {onToggle ? (
        <button type="button" aria-expanded={open} onClick={onToggle} className={cn(row, "cursor-pointer transition-colors hover:bg-surface-2/70 focus-visible:-outline-offset-2")}>
          {body}
        </button>
      ) : (
        <div className={row}>{body}</div>
      )}
      {open && <div className="vk-rise pb-5">{children}</div>}
    </li>
  );
}

const LIST = "divide-y divide-line border-y border-line";

function RowForm({
  label,
  hint,
  onSubmit,
  onCancel,
  saving,
  error,
  submit,
  disabled,
  children,
}: {
  label: string;
  hint?: ReactNode;
  onSubmit: () => void;
  onCancel: () => void;
  saving: boolean;
  error: unknown;
  submit: string;
  disabled?: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <form
      aria-label={label}
      className="flex max-w-2xl flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      {hint && <p className="text-sm text-muted">{hint}</p>}
      {children}
      <Notice tone="bad" lines={error ? errorLines(error) : []} />
      <div className="flex gap-2">
        <Button type="submit" disabled={saving || disabled}>
          {submit}
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

const TWO = "grid items-start gap-4 sm:grid-cols-2";

// ---- the business profile, one part at a time ----

interface PartProps {
  profile: ComplianceProfile;
  onDone: () => void;
}

/** Saves one part; the rest of the profile is sent back unchanged (the api replaces it whole). */
function useSavePart(profile: ComplianceProfile, onDone: () => void) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (patch: Partial<ComplianceProfile>) => {
      const p = { ...profile, ...patch };
      return putProfile({
        kyc_status: p.kyc_status,
        kyc_document_type: p.kyc_document_type,
        kyc_reference: orNull(p.kyc_reference),
        a2p_declaration_status: p.a2p_declaration_status,
        a2p_declared_at: p.a2p_declared_at ? p.a2p_declared_at.slice(0, 10) : null,
        a2p_declaration_ref: orNull(p.a2p_declaration_ref),
        dlt_pe_id: orNull(p.dlt_pe_id),
        dlt_tm_id: orNull(p.dlt_tm_id),
        is_bfsi: p.is_bfsi,
        bfsi_regulator: p.is_bfsi ? p.bfsi_regulator : null,
        calling_window_start: hhmm(p.calling_window_start) || null,
        calling_window_end: hhmm(p.calling_window_end) || null,
      });
    },
    onSuccess: (saved) => {
      qc.setQueryData(["compliance-profile"], saved);
      toast(t("org.saved"), "ok");
      onDone();
    },
  });
}

function KycForm({ profile, onDone, platformReview }: PartProps & { platformReview: boolean }) {
  const { t } = useTranslation();
  const save = useSavePart(profile, onDone);
  const [doc, setDoc] = useState(profile.kyc_document_type ?? "");
  const [ref, setRef] = useState(profile.kyc_reference ?? "");
  const [status, setStatus] = useState(profile.kyc_status);
  // A GST number has a fixed shape: 2 digits, the 10-letter PAN, then 3 more characters.
  const badGst = doc === "gst" && ref.trim() !== "" && !/^\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]$/i.test(ref.trim());
  const changed = doc !== (profile.kyc_document_type ?? "") || ref.trim() !== (profile.kyc_reference ?? "");
  return (
    <RowForm
      label={t("compliance.kycTitle")}
      hint={platformReview ? t("compliance.reviewedByVakta") : undefined}
      submit={platformReview ? t("compliance.sendForCheck") : t("common.save")}
      disabled={(badGst && changed) || (platformReview && (!doc || !ref.trim() || (!changed && profile.kyc_status !== "not_started")))}
      saving={save.isPending}
      error={save.error}
      onCancel={onDone}
      onSubmit={() =>
        save.mutate({
          kyc_document_type: (doc || null) as ComplianceProfile["kyc_document_type"],
          kyc_reference: ref,
          // Vakta approves; the business can only send.
          kyc_status: platformReview ? "submitted" : status,
        })
      }
    >
      <div className={TWO}>
        <Field label={t("compliance.f.kyc_document_type")}>
          {(p) => (
            <Select {...p} value={doc} onChange={(e) => setDoc(e.target.value as typeof doc)}>
              <option value="">—</option>
              {(["gst", "cin", "udyam"] as const).map((d) => (
                <option key={d} value={d}>
                  {t(`compliance.docs.${d}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("compliance.f.kyc_reference")} error={badGst ? t("compliance.badGst") : undefined}>{(p) => <Input {...p} value={ref} maxLength={100} onChange={(e) => setRef(e.target.value)} />}</Field>
        {!platformReview && (
          <Field label={t("compliance.f.kyc_status")}>
            {(p) => (
              <Select {...p} value={status} onChange={(e) => setStatus(e.target.value as KycStatus)}>
                {KYC.map((k) => (
                  <option key={k} value={k}>
                    {t(`compliance.kyc.${k}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
      </div>
    </RowForm>
  );
}

function A2pForm({ profile, onDone }: PartProps) {
  const { t } = useTranslation();
  const save = useSavePart(profile, onDone);
  const [yes, setYes] = useState(profile.a2p_declaration_status === "confirmed");
  const [on, setOn] = useState(profile.a2p_declared_at?.slice(0, 10) ?? "");
  const [ref, setRef] = useState(profile.a2p_declaration_ref ?? "");
  return (
    <RowForm
      label={t("compliance.f.a2p")}
      hint={t("compliance.a2pHelp")}
      submit={t("common.save")}
      saving={save.isPending}
      error={save.error}
      onCancel={onDone}
      onSubmit={() => save.mutate({ a2p_declaration_status: yes ? "confirmed" : "not_declared", a2p_declared_at: on || null, a2p_declaration_ref: ref })}
    >
      <Switch label={t("compliance.a2pYes")} checked={yes} onChange={setYes} />
      {yes && (
        <div className={TWO}>
          <Field label={t("compliance.f.declaredOn")}>{(p) => <Input {...p} type="date" required value={on} onChange={(e) => setOn(e.target.value)} />}</Field>
          <Field label={t("compliance.f.a2p_declaration_ref")} hint={t("compliance.ifAny")}>
            {(p) => <Input {...p} value={ref} maxLength={200} onChange={(e) => setRef(e.target.value)} />}
          </Field>
        </div>
      )}
    </RowForm>
  );
}

function DltForm({ profile, onDone }: PartProps) {
  const { t } = useTranslation();
  const save = useSavePart(profile, onDone);
  const [pe, setPe] = useState(profile.dlt_pe_id ?? "");
  const [tm, setTm] = useState(profile.dlt_tm_id ?? "");
  return (
    <RowForm
      label={t("compliance.dltTitle")}
      hint={t("compliance.dltHelp")}
      submit={t("common.save")}
      saving={save.isPending}
      error={save.error}
      onCancel={onDone}
      onSubmit={() => save.mutate({ dlt_pe_id: pe, dlt_tm_id: tm })}
    >
      <div className={TWO}>
        <Field label={t("compliance.f.dlt_pe_id")}>{(p) => <Input {...p} value={pe} maxLength={40} onChange={(e) => setPe(e.target.value)} />}</Field>
        <Field label={t("compliance.f.dlt_tm_id")} hint={t("compliance.ifAny")}>
          {(p) => <Input {...p} value={tm} maxLength={40} onChange={(e) => setTm(e.target.value)} />}
        </Field>
      </div>
    </RowForm>
  );
}

function HoursForm({ profile, onDone, reference }: PartProps & { reference?: ComplianceReference }) {
  const { t } = useTranslation();
  const save = useSavePart(profile, onDone);
  const [from, setFrom] = useState(hhmm(profile.calling_window_start));
  const [to, setTo] = useState(hhmm(profile.calling_window_end));
  const w = reference?.platform_window;
  return (
    <RowForm
      label={t("compliance.hoursTitle")}
      hint={w ? t("compliance.hoursHelp", w) : undefined}
      submit={t("common.save")}
      saving={save.isPending}
      error={save.error}
      onCancel={onDone}
      onSubmit={() => save.mutate({ calling_window_start: from || null, calling_window_end: to || null })}
    >
      <div className={TWO}>
        <Field label={t("compliance.f.hoursFrom")}>{(p) => <Input {...p} type="time" required={!!to} value={from} onChange={(e) => setFrom(e.target.value)} />}</Field>
        <Field label={t("compliance.f.hoursTo")}>{(p) => <Input {...p} type="time" required={!!from} value={to} onChange={(e) => setTo(e.target.value)} />}</Field>
      </div>
      {(from || to) && (
        <div>
          <button
            type="button"
            className="text-sm font-medium text-accent hover:underline"
            onClick={() => {
              setFrom("");
              setTo("");
            }}
          >
            {t("compliance.useFullHours")}
          </button>
        </div>
      )}
    </RowForm>
  );
}

function TypeForm({ profile, onDone }: PartProps) {
  const { t } = useTranslation();
  const save = useSavePart(profile, onDone);
  const [yes, setYes] = useState(profile.is_bfsi);
  const [by, setBy] = useState(profile.bfsi_regulator ?? "");
  return (
    <RowForm
      label={t("compliance.typeTitle")}
      hint={t("compliance.typeHelp")}
      submit={t("common.save")}
      disabled={yes && !by}
      saving={save.isPending}
      error={save.error}
      onCancel={onDone}
      onSubmit={() => save.mutate({ is_bfsi: yes, bfsi_regulator: (by || null) as ComplianceProfile["bfsi_regulator"] })}
    >
      <Switch label={t("compliance.f.bfsi")} checked={yes} onChange={setYes} />
      {yes && (
        <div className={TWO}>
          <Field label={t("compliance.f.regulator")}>
            {(p) => (
              <Select {...p} value={by} onChange={(e) => setBy(e.target.value as typeof by)}>
                <option value="">—</option>
                {(["rbi", "irdai", "sebi", "pfrda"] as const).map((r) => (
                  <option key={r} value={r}>
                    {r.toUpperCase()}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
      )}
    </RowForm>
  );
}

// ---- calling numbers ----

function NumberRow({
  n,
  profile,
  reference,
  canEdit,
  open,
  onToggle,
}: {
  n: PhoneNumber;
  profile: ComplianceProfile;
  reference?: ComplianceReference;
  canEdit: boolean;
  open: boolean;
  onToggle: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["phone-numbers"] });
  const update = useMutation({ mutationFn: (body: Parameters<typeof updateNumber>[1]) => updateNumber(n.id, body), onSuccess: refresh });
  const unlink = useMutation({ mutationFn: () => removeNumber(n.id), onSuccess: refresh });
  const [confirm, setConfirm] = useState(false);
  const problems = numberProblems(n, profile, reference);
  const off = n.status !== "active";
  const uses = n.allowed_categories.map((c) => t(`compliance.uses.${c}`, { defaultValue: c })).join(", ");
  const failed = update.error ?? unlink.error;
  return (
    <Row
      title={<span className="tabular-nums">{n.e164}</span>}
      line={[n.label, uses ? t("compliance.goodFor", { list: uses }) : null].filter(Boolean).join(" · ")}
      extra={
        !off &&
        problems.length > 0 && (
          <span className="mt-1.5 block space-y-0.5 text-sm">
            {problems.map((p) => (
              <span key={p} className="block">
                {t(`compliance.problem.${p}`)}
              </span>
            ))}
            {n.dlt_header_status === "rejected" && n.reject_reason && <span className="block">{t("compliance.rejectedWhy", { reason: n.reject_reason })}</span>}
          </span>
        )
      }
      status={
        off ? (
          <StatusPill tone="neutral">{t("compliance.switchedOff")}</StatusPill>
        ) : (
          <StatusPill tone={problems.length ? "warn" : "ok"}>{t(problems.length ? "compliance.notReady" : "compliance.ready")}</StatusPill>
        )
      }
      open={open && canEdit}
      onToggle={canEdit ? onToggle : undefined}
    >
      <div className="flex max-w-2xl flex-col gap-4">
        <Switch label={t("compliance.numberOn")} checked={!off} disabled={update.isPending} onChange={(on) => update.mutate({ status: on ? "active" : "inactive" })} />
        <Switch
          label={t("compliance.declaredToOperator")}
          checked={n.a2p_declared}
          disabled={update.isPending}
          onChange={(a2p_declared) => update.mutate({ a2p_declared })}
        />
        {needsDlt(n) && !reference?.platform_review && (
          <Field label={t("compliance.dltHeader")}>
            {(p) => (
              <Select {...p} className="sm:w-60" value={n.dlt_header_status} onChange={(e) => update.mutate({ dlt_header_status: e.target.value as HeaderStatus })}>
                {(["pending", "approved", "rejected"] as const).map((s) => (
                  <option key={s} value={s}>
                    {t(`compliance.header.${s}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Notice tone="bad" lines={failed ? errorLines(failed) : []} />
        <div>
          <Button size="sm" variant="danger" onClick={() => setConfirm(true)} disabled={unlink.isPending}>
            {t("compliance.unlink")}
          </Button>
        </div>
      </div>
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        onConfirm={() => {
          setConfirm(false);
          unlink.mutate();
        }}
        title={t("compliance.unlinkTitle", { number: n.e164 })}
        confirmLabel={t("compliance.unlink")}
        danger
      >
        <p className="text-sm">{t("compliance.unlinkBody")}</p>
      </ConfirmDialog>
    </Row>
  );
}

function AddNumber({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [declared, setDeclared] = useState(false);
  const add = useMutation({
    mutationFn: () => createNumber({ number, label, a2p_declared: declared }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["phone-numbers"] });
      onDone();
    },
  });
  return (
    <div className="vk-rise py-5">
      <RowForm
        label={t("compliance.addNumber")}
        hint={
          <>
            {t("compliance.numbersKinds")}{" "}
            <a href="/contact" target="_blank" rel="noreferrer" className="font-medium text-accent hover:underline">
              {t("compliance.needNumber")}
            </a>
          </>
        }
        submit={t("compliance.addNumberShort")}
        disabled={!number.trim()}
        saving={add.isPending}
        error={add.error}
        onCancel={onDone}
        onSubmit={() => add.mutate()}
      >
        <div className={TWO}>
          <Field label={t("compliance.number")}>
            {(p) => <Input {...p} value={number} required autoFocus inputMode="tel" placeholder="1601234567" onChange={(e) => setNumber(e.target.value)} />}
          </Field>
          <Field label={t("compliance.label")}>
            {(p) => <Input {...p} value={label} placeholder={t("compliance.labelExample")} onChange={(e) => setLabel(e.target.value)} />}
          </Field>
        </div>
        <Switch label={t("compliance.declaredToOperator")} checked={declared} onChange={setDeclared} />
      </RowForm>
    </div>
  );
}

// ---- do-not-call list ----

function AddDnc({ isAdmin, onDone }: { isAdmin: boolean; onDone: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState<"opt_out" | "complaint" | "manual">("manual");
  const [note, setNote] = useState("");
  const [erase, setErase] = useState(false);
  const add = useMutation({
    mutationFn: async () => {
      if (erase) return t((await eraseByPhone(phone)).found ? "compliance.erased" : "compliance.nothingHeld");
      const r = await addSuppression({ phone, reason, note });
      return t("compliance.added", { consents: r.consents_revoked, calls: r.calls_cancelled });
    },
    onSuccess: (message) => {
      void qc.invalidateQueries({ queryKey: ["suppressions"] });
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      toast(message, "ok");
      onDone();
    },
  });
  return (
    <div className="vk-rise py-5">
      <RowForm
        label={t("compliance.addDnc")}
        submit={t(erase ? "compliance.eraseSubmit" : "compliance.addNumberShort")}
        disabled={!phone.trim()}
        saving={add.isPending}
        error={add.error}
        onCancel={onDone}
        onSubmit={() => add.mutate()}
      >
        <div className={TWO}>
          <Field label={t("contacts.phone")}>{(p) => <Input {...p} value={phone} required autoFocus inputMode="tel" onChange={(e) => setPhone(e.target.value)} />}</Field>
          <Field label={t("compliance.reason")}>
            {(p) => (
              <Select {...p} value={reason} disabled={erase} onChange={(e) => setReason(e.target.value as typeof reason)}>
                {(["manual", "opt_out", "complaint"] as const).map((r) => (
                  <option key={r} value={r}>
                    {t(`compliance.reasons.${r}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t("compliance.note")} hint={t("compliance.ifAny")}>
            {(p) => <Input {...p} value={note} disabled={erase} onChange={(e) => setNote(e.target.value)} />}
          </Field>
        </div>
        {isAdmin && (
          <div>
            <Checkbox label={t("compliance.eraseToo")} checked={erase} onChange={(e) => setErase(e.target.checked)} />
            {erase && <p className="mt-1.5 text-sm text-warn">{t("compliance.eraseHint")}</p>}
          </div>
        )}
      </RowForm>
    </div>
  );
}

function DoNotCall({ canEdit, isAdmin, adding, setAdding }: { canEdit: boolean; isAdmin: boolean; adding: boolean; setAdding: (on: boolean) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const list = useQuery({ queryKey: ["suppressions", search], queryFn: () => listSuppressions(search) });
  const [leaving, setLeaving] = useState<{ id: string; number: string } | null>(null);
  const [why, setWhy] = useState("");
  const remove = useMutation({
    mutationFn: removeSuppression,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["suppressions"] });
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      setLeaving(null);
    },
  });
  const items = list.data?.items ?? [];
  return (
    <Block
      title={t("compliance.dnc")}
      hint={t("compliance.dncHelp")}
      action={
        canEdit &&
        !adding && (
          <Button size="sm" variant="secondary" className="shrink-0" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            {t("compliance.addNumberShort")}
          </Button>
        )
      }
    >
      {adding && <AddDnc isAdmin={isAdmin} onDone={() => setAdding(false)} />}
      {(search || items.length > 5) && (
        <div className="my-3">
          <SearchBox label={t("compliance.searchNumbers")} placeholder={t("compliance.searchNumbers")} value={search} onSearch={setSearch} />
        </div>
      )}
      {list.isPending ? (
        <LoadingBlock rows={2} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : items.length === 0 ? (
        <p className="border-y border-line py-5 text-sm text-muted">{t(search ? "compliance.noMatch" : "compliance.noSuppressions")}</p>
      ) : (
        <ul className={LIST}>
          {items.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="font-medium tabular-nums">{s.phone_e164}</p>
                <p className="text-sm text-muted">
                  {t(`compliance.reasons.${s.reason}`)} · {dateTime(s.created_at)}
                  {s.note ? ` · ${s.note}` : ""}
                </p>
              </div>
              {isAdmin && ["manual", "opt_out", "invalid"].includes(s.reason) && (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={t("compliance.removeNumber", { number: s.phone_e164 })}
                  onClick={() => {
                    remove.reset();
                    setWhy("");
                    setLeaving({ id: s.id, number: s.phone_e164 });
                  }}
                >
                  {t("common.remove")}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={leaving !== null}
        onClose={() => setLeaving(null)}
        onConfirm={() => leaving && remove.mutate({ id: leaving.id, reason: why })}
        title={t("compliance.removeTitle", { number: leaving?.number })}
        confirmLabel={t("common.remove")}
        danger
        busy={remove.isPending || why.trim().length < 3}
        error={remove.error}
      >
        <p className="mb-4">{t("compliance.removeBody")}</p>
        <Field label={t("compliance.removeWhy")} hint={t("compliance.removeWhyHint")}>
          {(p) => <Input {...p} value={why} required maxLength={300} onChange={(e) => setWhy(e.target.value)} />}
        </Field>
      </ConfirmDialog>
    </Block>
  );
}

// ---- the page ----

/** One line at the top: can this business call yet, and if not, what is left. */
function Readiness({ left, waiting }: { left: number; waiting: boolean }) {
  const { t } = useTranslation();
  const ok = left === 0;
  const Icon = ok ? Check : TriangleAlert;
  return (
    <div role="status" className={cn("mb-10 flex items-start gap-3.5 rounded-card px-5 py-4", ok ? "bg-ok-bg" : "bg-warn-bg")}>
      <Icon className={cn("mt-0.5 size-5 shrink-0", ok ? "text-ok" : "text-warn")} aria-hidden />
      <div>
        <p className="text-lg leading-snug font-semibold">{ok ? t("compliance.readyTitle") : t("compliance.leftTitle", { count: left })}</p>
        <p className="mt-0.5 text-sm">{t(ok ? "compliance.readyBody" : waiting ? "compliance.waitingBody" : "compliance.leftBody")}</p>
      </div>
    </div>
  );
}

function Rules({ r }: { r: ComplianceReference }) {
  const { t } = useTranslation();
  const rules = [
    { icon: Clock, title: t("compliance.rule.hours", spoken(r.platform_window)), body: t("compliance.rule.hoursBody") },
    {
      icon: CalendarCheck,
      title: t("compliance.rule.consent"),
      body: t("compliance.rule.consentBody", { promo: r.consent_validity.promotional_days, service: r.consent_validity.service_days }),
    },
    { icon: PhoneOff, title: t("compliance.rule.dnd"), body: t("compliance.rule.dndBody") },
    { icon: ShieldCheck, title: t("compliance.rule.optOut"), body: t("compliance.rule.optOutBody") },
  ];
  return (
    <aside aria-labelledby="rules-title" className="lg:border-l lg:border-line lg:pl-10">
      <h2 id="rules-title" className="text-xl font-semibold">
        {t("compliance.rules")}
      </h2>
      <p className="mt-1 text-sm text-muted">{t("compliance.rulesHelp")}</p>
      <ul className="mt-5 space-y-5">
        {rules.map(({ icon: Icon, title, body }) => (
          <li key={title} className="flex gap-3">
            <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
            <div>
              <p className="text-sm font-medium">{title}</p>
              <p className="mt-0.5 text-sm text-muted">{body}</p>
            </div>
          </li>
        ))}
      </ul>
    </aside>
  );
}

const KYC_TONE: Record<KycStatus, Tone> = { not_started: "warn", submitted: "neutral", approved: "ok", rejected: "bad" };

function Content({
  profile: p,
  numbers,
  reference: r,
  canEdit,
  isAdmin,
}: {
  profile: ComplianceProfile;
  numbers: PhoneNumber[];
  reference?: ComplianceReference;
  canEdit: boolean;
  isAdmin: boolean;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<string | null>(null);
  const close = () => setOpen(null);
  const toggle = (key: string) => (isAdmin ? () => setOpen((o) => (o === key ? null : key)) : undefined);
  const review = r?.platform_review ?? false;
  const left = stepsLeft(p, numbers, r);
  const onlyWaiting = review && p.kyc_status === "submitted" && left.length === 1 && left[0] === "kyc";
  const declared = p.a2p_declaration_status === "confirmed";
  const hours = p.calling_window_start && p.calling_window_end;
  const dltNeeded = numbers.some(needsDlt);

  return (
    <>
      <Readiness left={left.length} waiting={onlyWaiting} />
      <div className="grid items-start gap-x-12 gap-y-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,18rem)] xl:grid-cols-[minmax(0,1fr)_minmax(0,21rem)]">
        <div className="min-w-0 space-y-12">
          <Block title={t("compliance.before")} hint={t(isAdmin ? "compliance.beforeHelp" : "compliance.adminOnly")}>
            <ul className={LIST}>
              <Row
                title={t("compliance.kycTitle")}
                line={p.kyc_document_type ? [t(`compliance.docs.${p.kyc_document_type}`), p.kyc_reference].filter(Boolean).join(" · ") : t("compliance.kycLine")}
                status={
                  <StatusPill tone={KYC_TONE[p.kyc_status]}>
                    {t(p.kyc_status === "not_started" ? "compliance.toDo" : p.kyc_status === "submitted" && review ? "compliance.checking" : `compliance.kyc.${p.kyc_status}`)}
                  </StatusPill>
                }
                extra={
                  p.kyc_status === "rejected" && (
                    <span className="mt-1.5 block text-sm">
                      {p.kyc_reject_reason ? t("compliance.rejectedWhy", { reason: p.kyc_reject_reason }) : t("compliance.rejectedNoWhy")}
                    </span>
                  )
                }
                open={open === "kyc"}
                onToggle={toggle("kyc")}
              >
                <KycForm profile={p} onDone={close} platformReview={review} />
              </Row>
              <Row
                title={t("compliance.f.a2p")}
                line={
                  declared && p.a2p_declared_at
                    ? [t("compliance.declaredOnDate", { date: dateOnly(p.a2p_declared_at) }), p.a2p_declaration_ref].filter(Boolean).join(" · ")
                    : t("compliance.a2pLine")
                }
                status={<StatusPill tone={declared ? "ok" : "warn"}>{t(declared ? "compliance.declared" : "compliance.toDo")}</StatusPill>}
                open={open === "a2p"}
                onToggle={toggle("a2p")}
              >
                <A2pForm profile={p} onDone={close} />
              </Row>
              <Row
                title={t("compliance.dltTitle")}
                line={p.dlt_pe_id ? t("compliance.dltIs", { id: p.dlt_pe_id }) : t("compliance.dltLine")}
                status={
                  <StatusPill tone={p.dlt_pe_id ? "ok" : dltNeeded ? "warn" : "neutral"}>
                    {t(p.dlt_pe_id ? "compliance.addedWord" : dltNeeded ? "compliance.toDo" : "compliance.notNeeded")}
                  </StatusPill>
                }
                open={open === "dlt"}
                onToggle={toggle("dlt")}
              >
                <DltForm profile={p} onDone={close} />
              </Row>
            </ul>
          </Block>

          <Block
            title={t("compliance.numbers")}
            hint={t("compliance.numbersHelp")}
            action={
              isAdmin &&
              open !== "add-number" && (
                <Button size="sm" variant="secondary" className="shrink-0" icon={<Plus className="size-4" aria-hidden />} onClick={() => setOpen("add-number")}>
                  {t("compliance.addNumberShort")}
                </Button>
              )
            }
          >
            {open === "add-number" && <AddNumber onDone={close} />}
            {numbers.length === 0 ? (
              <p className="border-y border-line py-5 text-sm text-muted">{t("compliance.noNumbers")}</p>
            ) : (
              <ul className={LIST}>
                {numbers.map((n) => (
                  <NumberRow key={n.id} n={n} profile={p} reference={r} canEdit={isAdmin} open={open === n.id} onToggle={() => setOpen((o) => (o === n.id ? null : n.id))} />
                ))}
              </ul>
            )}
          </Block>

          <Block title={t("compliance.settings")}>
            <ul className={LIST}>
              <Row
                title={t("compliance.hoursTitle")}
                line={
                  hours
                    ? t("compliance.hoursLine", { start: clockTime(p.calling_window_start ?? ""), end: clockTime(p.calling_window_end ?? "") })
                    : r
                      ? t("compliance.hoursFull", spoken(r.platform_window))
                      : undefined
                }
                open={open === "hours"}
                onToggle={toggle("hours")}
              >
                <HoursForm profile={p} onDone={close} reference={r} />
              </Row>
              <Row
                title={t("compliance.typeTitle")}
                line={p.is_bfsi ? t("compliance.typeYes", { by: p.bfsi_regulator?.toUpperCase() ?? "—" }) : t("compliance.typeNo")}
                open={open === "type"}
                onToggle={toggle("type")}
              >
                <TypeForm profile={p} onDone={close} />
              </Row>
            </ul>
          </Block>

          <DoNotCall canEdit={canEdit} isAdmin={isAdmin} adding={open === "add-dnc"} setAdding={(on) => setOpen(on ? "add-dnc" : null)} />
        </div>
        {r && <Rules r={r} />}
      </div>
    </>
  );
}

/** Settings > Compliance: can we call yet, what is left, the calling numbers, calling hours and
 * the do-not-call list. Everything is read as plain text; a row opens to change it. */
export function CompliancePage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const profile = useQuery({ queryKey: ["compliance-profile"], queryFn: getProfile });
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  const failed = profile.isError ? profile : numbers.isError ? numbers : reference.isError ? reference : null;
  return (
    <>
      <PageHeader title={t("compliance.title")} subtitle={t("compliance.subtitle")} />
      {failed ? (
        <ErrorState error={failed.error} onRetry={() => void failed.refetch()} />
      ) : !profile.data || !numbers.data || !reference.data ? (
        <LoadingBlock rows={6} />
      ) : (
        <Content profile={profile.data} numbers={numbers.data} reference={reference.data} canEdit={canEdit} isAdmin={isAdmin} />
      )}
    </>
  );
}
