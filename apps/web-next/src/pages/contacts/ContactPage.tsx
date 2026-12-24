import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  addConsent,
  contactTimeline,
  deleteContact,
  eraseContact,
  getContact,
  optOut,
  revokeConsent,
  updateContact,
  type Consent,
  type ConsentSource,
  type Contact,
  type Purpose,
} from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  Card,
  Checkbox,
  ChipInput,
  ConfirmDialog,
  DetailList,
  EmptyState,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  Select,
  StatusPill,
  Timeline,
} from "../../components/kit";
import { dateTime } from "../../lib/format";
import { humanize } from "../../api/calls";
import { readableReason } from "../../lib/callFailure";
import { useBlockedLabel } from "../calls/CallProblem";
import { AddFollowUp, PhoneLink } from "../followups/AddFollowUp";
import { contactStatusPill } from "./contactLabels";
import { PURPOSES } from "./ContactsPage";

const SOURCES: ConsentSource[] = ["web_form", "ivr", "paper", "verbal_recorded", "dlt", "import", "other"];

function useInvalidate(id: string) {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["contact", id] });
    void qc.invalidateQueries({ queryKey: ["contact-timeline", id] });
    void qc.invalidateQueries({ queryKey: ["contacts"] });
  };
}

function Details({ c, canEdit }: { c: Contact; canEdit: boolean }) {
  const { t } = useTranslation();
  const refresh = useInvalidate(c.id);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(c.name);
  const [email, setEmail] = useState(c.email ?? "");
  const [tags, setTags] = useState(c.tags);
  const save = useMutation({
    mutationFn: () => updateContact(c.id, { name, email: email.trim() || null, tags }),
    onSuccess: () => {
      refresh();
      setEditing(false);
    },
  });
  if (editing) {
    return (
      <Card title={t("contact.details")}>
        <form
          aria-label={t("contact.edit")}
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label={t("contacts.name")}>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
          <Field label={t("contact.email")}>{(p) => <Input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
          <ChipInput label={t("contacts.tags")} items={tags} onChange={setTags} max={20} />
          <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setEditing(false)}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {t("common.save")}
            </Button>
          </div>
        </form>
      </Card>
    );
  }
  return (
    <Card
      title={t("contact.details")}
      action={
        canEdit &&
        c.status !== "erased" && (
          <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
            {t("common.edit")}
          </Button>
        )
      }
    >
      <DetailList
        layout="rows"
        items={[
          { label: t("contacts.phone"), value: c.phone_e164 ? <PhoneLink phone={c.phone_e164} /> : "—" },
          { label: t("contact.email"), value: c.email ?? "—" },
          { label: t("contact.language"), value: t(`languages.${c.language}`, { defaultValue: c.language }) },
          { label: t("contact.timezone"), value: c.timezone },
          { label: t("contact.source"), value: t(`contact.addedBy.${c.source}`, { defaultValue: humanize(c.source) }) },
          { label: t("contact.added"), value: dateTime(c.created_at) },
          ...Object.entries(c.custom_fields).map(([k, v]) => ({ label: k, value: String(v) })),
          {
            label: t("contacts.tags"),
            value:
              c.tags.length === 0 ? (
                "—"
              ) : (
                <span className="flex flex-wrap gap-1">
                  {c.tags.map((tag) => (
                    <span key={tag} className="rounded-full bg-surface-2 px-2 py-0.5 text-xs">
                      {tag}
                    </span>
                  ))}
                </span>
              ),
          },
        ]}
      />
    </Card>
  );
}

function ConsentRow({ c, contactId, canEdit }: { c: Consent; contactId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const refresh = useInvalidate(contactId);
  const revoke = useMutation({ mutationFn: () => revokeConsent(contactId, c.id, "revoked by user"), onSuccess: refresh });
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-3 last:border-0">
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {t(`contacts.purpose.${c.purpose}`)}
          {c.valid ? (
            <StatusPill tone="ok">{t("contact.valid")}</StatusPill>
          ) : (
            <StatusPill tone="neutral">{c.revoked_at ? t("contact.revoked") : t("contact.expired")}</StatusPill>
          )}
          {c.purpose === "promotional" &&
            (c.dlt_registered ? <StatusPill tone="ok">{t("contact.onDlt")}</StatusPill> : <StatusPill tone="warn">{t("contact.notOnDlt")}</StatusPill>)}
        </p>
        <p className="text-xs text-muted">
          {t("contact.consentLine", {
            source: t(`contact.sources.${c.source}`, { defaultValue: c.source }),
            captured: dateTime(c.captured_at),
            expires: dateTime(c.expires_at),
            evidence: c.evidence_ref.replace(/^import [0-9a-f-]{36}: /, ""),
          })}
        </p>
      </div>
      {canEdit && c.valid && (
        <Button size="sm" variant="ghost" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
          {t("contact.revoke")}
        </Button>
      )}
    </li>
  );
}

function AddConsent({ contactId, onDone }: { contactId: string; onDone: () => void }) {
  const { t } = useTranslation();
  const refresh = useInvalidate(contactId);
  const [purpose, setPurpose] = useState<Purpose>("service");
  const [source, setSource] = useState<ConsentSource>("web_form");
  const [evidence, setEvidence] = useState("");
  const [capturedAt, setCapturedAt] = useState("");
  const [dlt, setDlt] = useState(false);
  // The button that opened this form is gone: go on in the form, not at the top of the page.
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => form.current?.querySelector<HTMLElement>("[role=combobox], input")?.focus(), []);
  const add = useMutation({
    mutationFn: () =>
      addConsent(contactId, {
        purpose,
        source,
        evidence_ref: evidence,
        captured_at: capturedAt ? new Date(capturedAt).toISOString() : undefined,
        dlt_registered: dlt,
      }),
    onSuccess: () => {
      refresh();
      onDone();
    },
  });
  return (
    <form
      ref={form}
      aria-label={t("contact.recordConsent")}
      className="mb-3 flex flex-col gap-4 rounded-card border border-line bg-surface-2/40 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("contact.purpose")}>
          {(p) => (
            <Select {...p} value={purpose} onChange={(e) => setPurpose(e.target.value as Purpose)}>
              {PURPOSES.map((x) => (
                <option key={x} value={x}>
                  {t(`contacts.purpose.${x}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("contact.how")}>
          {(p) => (
            <Select {...p} value={source} onChange={(e) => setSource(e.target.value as ConsentSource)}>
              {SOURCES.map((s) => (
                <option key={s} value={s}>
                  {t(`contact.sources.${s}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("contact.evidence")} hint={t("contact.evidenceHint")}>
          {(p) => <Input {...p} value={evidence} required onChange={(e) => setEvidence(e.target.value)} />}
        </Field>
        <Field label={t("contact.givenOn")} hint={t("contact.givenOnHint")}>
          {(p) => <Input {...p} type="datetime-local" value={capturedAt} onChange={(e) => setCapturedAt(e.target.value)} />}
        </Field>
      </div>
      <Checkbox label={t("contact.dlt")} checked={dlt} onChange={(e) => setDlt(e.target.checked)} />
      <Notice tone="bad" lines={add.isError ? errorLines(add.error) : []} />
      <div className="flex gap-2">
        <Button type="submit" disabled={add.isPending || !evidence.trim()}>
          {t("contact.saveConsent")}
        </Button>
        <Button variant="secondary" onClick={onDone}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

type Danger = "opt_out" | "delete" | "erase";

function DangerZone({ c, isAdmin }: { c: Contact; isAdmin: boolean }) {
  const { t } = useTranslation();
  const refresh = useInvalidate(c.id);
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState<Danger | null>(null);
  const opt = useMutation({ mutationFn: () => optOut(c.id), onSuccess: () => { setConfirm(null); refresh(); } });
  const del = useMutation({ mutationFn: () => deleteContact(c.id), onSuccess: () => void navigate("/contacts") });
  const erase = useMutation({ mutationFn: () => eraseContact(c.id), onSuccess: () => void navigate("/contacts") });
  const run = { opt_out: opt, delete: del, erase } as const;
  return (
    <Card title={t("contact.danger")}>
      <div className="flex flex-col gap-3">
        {opt.isSuccess && (
          <Notice tone="ok" lines={[t("contact.optedOut", { consents: opt.data.consents_revoked, calls: opt.data.calls_cancelled })]} />
        )}
        <div className="flex flex-wrap gap-2">
          {!c.suppressed && (
            <Button variant="secondary" onClick={() => setConfirm("opt_out")}>
              {t("contact.optOut")}
            </Button>
          )}
          <Button variant="secondary" onClick={() => setConfirm("delete")}>
            {t("common.delete")}
          </Button>
          {isAdmin && (
            <Button variant="danger" onClick={() => setConfirm("erase")}>
              {t("contact.erase")}
            </Button>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        onConfirm={() => confirm && run[confirm].mutate()}
        busy={opt.isPending || del.isPending || erase.isPending}
        error={confirm && run[confirm].error}
        title={confirm ? t(`contact.confirm.${confirm}.title`) : ""}
        confirmLabel={confirm ? t(`contact.confirm.${confirm}.button`) : ""}
        danger
      >
        {confirm ? t(`contact.confirm.${confirm}.body`) : null}
      </ConfirmDialog>
    </Card>
  );
}

/** The phone steps between dialling and the result: on the call page, not in a person's history. */
const CALL_STEP = /^Call (queued|validating|initiating|ringing|answered|in progress)$/i;

function History({ id }: { id: string }) {
  const { t } = useTranslation();
  const blockedLabel = useBlockedLabel();
  const timeline = useQuery({ queryKey: ["contact-timeline", id], queryFn: () => contactTimeline(id) });
  return (
    <Card title={t("contact.timeline")}>
      {timeline.isPending ? (
        <LoadingBlock rows={2} />
      ) : timeline.isError ? (
        <ErrorState error={timeline.error} onRetry={() => void timeline.refetch()} />
      ) : timeline.data.length === 0 ? (
        <p className="text-sm text-muted">{t("contact.nothingYet")}</p>
      ) : (
        <Timeline
          items={timeline.data.filter((item) => !CALL_STEP.test(item.title)).reverse().map((item, i) => ({
            key: `${item.at}-${i}`,
            title: item.title,
            meta: [
              dateTime(item.at),
              typeof item.detail.reason === "string" ? readableReason(item.detail.reason) : null,
              Array.isArray(item.detail.blocked_reasons) && item.detail.blocked_reasons.length > 0
                ? t("contact.blockedBy", { reasons: (item.detail.blocked_reasons as string[]).map(blockedLabel).join(" ") })
                : null,
            ]
              .filter(Boolean)
              .join(" · "),
          }))}
        />
      )}
    </Card>
  );
}

export function ContactPage() {
  const { t } = useTranslation();
  const { contactId = "" } = useParams();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const canFollowUp = org ? atLeast(org.role, "agent") : false;
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState(false); // the form was open: focus goes back to its button
  const doneAdding = () => {
    setAdding(false);
    setAdded(true);
  };
  const [followUp, setFollowUp] = useState(false);
  const contact = useQuery({ queryKey: ["contact", contactId], queryFn: () => getContact(contactId) });
  if (contact.isPending) return <LoadingBlock rows={6} />;
  if (contact.isError) return <ErrorState page error={contact.error} onRetry={() => void contact.refetch()} />;
  const c = contact.data;
  return (
    <>
      <PageHeader
        title={c.name || c.phone_e164 || t("contacts.contact")}
        subtitle={c.name ? (c.phone_e164 ?? undefined) : undefined}
        actions={
          canFollowUp &&
          c.status !== "erased" && (
            <Button variant="secondary" onClick={() => setFollowUp(true)}>
              {t("followups.add")}
            </Button>
          )
        }
      />
      {followUp && <AddFollowUp from={{ contact_id: c.id }} onClose={() => setFollowUp(false)} />}
      <div className="mb-4">{contactStatusPill(c, t)}</div>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Card
            title={t("contacts.consent")}
            action={
              canEdit &&
              c.status === "active" &&
              !adding && (
                <Button size="sm" variant="secondary" autoFocus={added} onClick={() => setAdding(true)}>
                  {t("contact.recordConsent")}
                </Button>
              )
            }
          >
            <p className="mb-3 text-sm text-muted">{t("contact.consentHelp")}</p>
            {adding && <AddConsent contactId={c.id} onDone={doneAdding} />}
            {c.consents.length === 0 ? (
              <EmptyState title={t("contact.noConsent")} />
            ) : (
              <ul>
                {c.consents.map((x) => (
                  <ConsentRow key={x.id} c={x} contactId={c.id} canEdit={canEdit} />
                ))}
              </ul>
            )}
          </Card>
          <History id={c.id} />
        </div>
        <aside className="flex min-w-0 flex-col gap-6" aria-label={t("contact.details")}>
          <Details key={c.updated_at} c={c} canEdit={canEdit} />
          {canEdit && c.status !== "erased" && <DangerZone c={c} isAdmin={isAdmin} />}
        </aside>
      </div>
    </>
  );
}
