import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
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
  PURPOSE_LABELS,
  revokeConsent,
  SOURCE_LABELS,
  STATUS_LABELS,
  updateContact,
  type Consent,
  type ConsentSource,
  type Contact,
  type Purpose,
} from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { DetailList, EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { SelectField, TextField } from "../../components/ui/Field";
import { formatDateTime, splitTags } from "./tags";

function useInvalidate(id: string) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["contact", id] });
    void queryClient.invalidateQueries({ queryKey: ["contact-timeline", id] });
    void queryClient.invalidateQueries({ queryKey: ["contacts"] });
  };
}

function Details({ c, canEdit }: { c: Contact; canEdit: boolean }) {
  const refresh = useInvalidate(c.id);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(c.name);
  const [email, setEmail] = useState(c.email ?? "");
  const [tags, setTags] = useState(c.tags.join(", "));
  const save = useMutation({
    mutationFn: () => updateContact(c.id, { name, email: email.trim() || null, tags: splitTags(tags) }),
    onSuccess: () => {
      refresh();
      setEditing(false);
    },
  });
  if (editing) {
    return (
      <Panel title="Details">
        <form
          aria-label="Edit contact"
          className="flex flex-col gap-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <div className="grid gap-4">
            <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} />
            <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            <TextField label="Tags" value={tags} onChange={(e) => setTags(e.target.value)} hint="Separate with commas" />
          </div>
          {save.isError && <ErrorAlert lines={errorLines(save.error)} />}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setEditing(false)}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={save.isPending}>
              Save
            </Button>
          </div>
        </form>
      </Panel>
    );
  }
  const fields: [string, string][] = [
    ["Phone", c.phone_e164 ?? "—"],
    ["Email", c.email ?? "—"],
    ["Language", c.language],
    ["Time zone", c.timezone],
    ["Source", c.source],
    ["Added", formatDateTime(c.created_at)],
    ...Object.entries(c.custom_fields).map(([k, v]): [string, string] => [k, String(v)]),
  ];
  return (
    <Panel
      title="Details"
      actions={
        canEdit &&
        c.status !== "erased" && (
          <Button size="sm" onClick={() => setEditing(true)}>
            Edit
          </Button>
        )
      }
    >
      <DetailList
        columns={1}
        items={[
          ...fields.map(([label, value]) => ({ label, value })),
          {
            label: "Tags",
            value: (
              <span className="mt-1 flex flex-wrap gap-1">
                {c.tags.length === 0
                  ? "—"
                  : c.tags.map((t) => (
                      <span key={t} className="rounded-md border border-line bg-surface-2 px-1.5 py-0.5 text-xs">
                        {t}
                      </span>
                    ))}
              </span>
            ),
          },
        ]}
      />
    </Panel>
  );
}

function ConsentRow({ c, contactId, canEdit }: { c: Consent; contactId: string; canEdit: boolean }) {
  const refresh = useInvalidate(contactId);
  const revoke = useMutation({ mutationFn: () => revokeConsent(contactId, c.id, "revoked by user"), onSuccess: refresh });
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-3 last:border-0">
      <div>
        <p className="text-sm font-medium">
          {PURPOSE_LABELS[c.purpose]}{" "}
          {c.valid ? <Badge tone="ok">Valid</Badge> : <Badge tone="neutral">{c.revoked_at ? "Revoked" : "Expired"}</Badge>}{" "}
          {c.purpose === "promotional" &&
            (c.dlt_registered ? <Badge tone="ok">On DLT</Badge> : <Badge tone="warn">Not on DLT</Badge>)}
        </p>
        <p className="text-xs text-muted">
          {SOURCE_LABELS[c.source as ConsentSource] ?? c.source} · captured {formatDateTime(c.captured_at)} · expires{" "}
          {formatDateTime(c.expires_at)} · evidence: {c.evidence_ref}
        </p>
      </div>
      {canEdit && c.valid && (
        <Button size="sm" variant="ghost" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
          Revoke
        </Button>
      )}
    </li>
  );
}

function AddConsent({ contactId, onDone }: { contactId: string; onDone: () => void }) {
  const refresh = useInvalidate(contactId);
  const [purpose, setPurpose] = useState<Purpose>("service");
  const [source, setSource] = useState<ConsentSource>("web_form");
  const [evidence, setEvidence] = useState("");
  const [capturedAt, setCapturedAt] = useState("");
  const [dlt, setDlt] = useState(false);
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
      aria-label="Record consent"
      className="mb-3 flex flex-col gap-4 rounded-lg border border-line bg-surface-2/40 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField label="Purpose" value={purpose} onChange={(e) => setPurpose(e.target.value as Purpose)}>
          {(Object.keys(PURPOSE_LABELS) as Purpose[]).map((p) => (
            <option key={p} value={p}>
              {PURPOSE_LABELS[p]}
            </option>
          ))}
        </SelectField>
        <SelectField label="How it was given" value={source} onChange={(e) => setSource(e.target.value as ConsentSource)}>
          {(Object.keys(SOURCE_LABELS) as ConsentSource[]).map((s) => (
            <option key={s} value={s}>
              {SOURCE_LABELS[s]}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Evidence"
          value={evidence}
          onChange={(e) => setEvidence(e.target.value)}
          required
          hint="Where the proof is kept: form ID, recording link, document number"
        />
        <TextField
          label="Given on"
          type="datetime-local"
          value={capturedAt}
          onChange={(e) => setCapturedAt(e.target.value)}
          hint="Leave empty for now. Validity runs from this time."
        />
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={dlt} onChange={(e) => setDlt(e.target.checked)} />
        Registered in the DLT consent register (required for promotional calls)
      </label>
      {add.isError && <ErrorAlert lines={errorLines(add.error)} />}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={add.isPending || !evidence.trim()}>
          Save consent
        </Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function DangerZone({ c, isAdmin }: { c: Contact; isAdmin: boolean }) {
  const refresh = useInvalidate(c.id);
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState<"opt_out" | "delete" | "erase" | null>(null);
  const opt = useMutation({ mutationFn: () => optOut(c.id), onSuccess: refresh });
  const del = useMutation({ mutationFn: () => deleteContact(c.id), onSuccess: () => void navigate("/contacts") });
  const erase = useMutation({ mutationFn: () => eraseContact(c.id), onSuccess: () => void navigate("/contacts") });
  const error = opt.error ?? del.error ?? erase.error;
  const texts = {
    opt_out:
      "Stop calling this number for good: it goes on the suppression list, its consents are revoked and queued calls are cancelled.",
    delete: "Hide this contact. Its history, consents and suppression stay.",
    erase:
      "Permanently remove this person's data (a DPDP erasure request). The number stays suppressed so it is never called again. This cannot be undone.",
  } as const;
  const run = { opt_out: opt, delete: del, erase } as const;
  return (
    <Panel title="Stop calling or remove" className="border-bad/30">
      {opt.isSuccess && (
        <div>
          <Alert tone="ok">
            Opted out: {opt.data.consents_revoked} consent(s) revoked, {opt.data.calls_cancelled} queued call(s)
            cancelled.
          </Alert>
        </div>
      )}
      {confirm ? (
        <div className={`${opt.isSuccess ? "mt-3" : ""} flex flex-col gap-3`}>
          <Alert tone="warn">{texts[confirm]}</Alert>
          <div className="flex gap-2">
            <Button
              variant="danger"
              disabled={run[confirm].isPending}
              onClick={() => run[confirm].mutate(undefined, { onSettled: () => setConfirm(null) })}
            >
              Yes, {confirm === "opt_out" ? "opt out" : confirm}
            </Button>
            <Button onClick={() => setConfirm(null)}>Cancel</Button>
          </div>
        </div>
      ) : (
        <div className={`${opt.isSuccess ? "mt-3" : ""} flex flex-wrap gap-2`}>
          {!c.suppressed && <Button onClick={() => setConfirm("opt_out")}>Opt out</Button>}
          <Button onClick={() => setConfirm("delete")}>Delete</Button>
          {isAdmin && (
            <Button variant="danger" onClick={() => setConfirm("erase")}>
              Erase personal data
            </Button>
          )}
        </div>
      )}
      {error && (
        <div className="mt-3">
          <ErrorAlert lines={errorLines(error)} />
        </div>
      )}
    </Panel>
  );
}

function Timeline({ id }: { id: string }) {
  const timeline = useQuery({ queryKey: ["contact-timeline", id], queryFn: () => contactTimeline(id) });
  return (
    <Panel title="Timeline">
      {timeline.isPending ? (
        <Skeleton className="h-16" />
      ) : timeline.isError ? (
        <ErrorAlert lines={errorLines(timeline.error)} />
      ) : timeline.data.length === 0 ? (
        <p className="text-sm text-muted">Nothing yet.</p>
      ) : (
        <ol className="ml-1.5 flex flex-col gap-4 border-l border-line pl-4">
          {timeline.data.map((item, i) => (
            <li key={`${item.at}-${i}`} className="relative">
              <span aria-hidden className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-surface bg-accent/70" />
              <p className="text-sm font-medium">{item.title}</p>
              <p className="text-xs text-muted">
                {formatDateTime(item.at)}
                {typeof item.detail.reason === "string" && item.detail.reason ? ` · ${item.detail.reason}` : ""}
                {Array.isArray(item.detail.blocked_reasons) && item.detail.blocked_reasons.length > 0
                  ? ` · blocked: ${(item.detail.blocked_reasons as string[]).join(", ")}`
                  : ""}
              </p>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

export function ContactPage() {
  const { contactId = "" } = useParams();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const [adding, setAdding] = useState(false);
  const contact = useQuery({ queryKey: ["contact", contactId], queryFn: () => getContact(contactId) });

  if (contact.isPending) return <Skeleton className="h-40" />;
  if (contact.isError) return <ErrorAlert lines={errorLines(contact.error)} />;
  const c = contact.data;
  return (
    <section aria-labelledby="contact-title" className="flex flex-col gap-6">
      <PageHeader
        id="contact-title"
        back={{ to: "/contacts", label: "Contacts" }}
        title={c.name || c.phone_e164}
        badges={
          c.suppressed ? (
            <Badge tone="bad">Suppressed</Badge>
          ) : (
            <Badge tone={c.status === "active" ? "ok" : "warn"}>{STATUS_LABELS[c.status]}</Badge>
          )
        }
        meta={c.name ? c.phone_e164 : undefined}
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Panel
            title="Consent"
            icon="shield"
            description="A campaign only calls a contact with valid consent for its category. Service consent lasts 7 days."
            actions={
              canEdit &&
              c.status === "active" &&
              !adding && (
                <Button size="sm" onClick={() => setAdding(true)}>
                  Record consent
                </Button>
              )
            }
            bodyClassName="flex flex-col gap-2"
          >
            {adding && <AddConsent contactId={c.id} onDone={() => setAdding(false)} />}
            {c.consents.length === 0 ? (
              <EmptyState compact icon="shield" title="No consent recorded." />
            ) : (
              <ul className="-my-3">
                {c.consents.map((x) => (
                  <ConsentRow key={x.id} c={x} contactId={c.id} canEdit={canEdit} />
                ))}
              </ul>
            )}
          </Panel>
          <Timeline id={c.id} />
        </div>
        <aside className="flex min-w-0 flex-col gap-6" aria-label="Contact details">
          <Details key={c.updated_at} c={c} canEdit={canEdit} />
          {canEdit && c.status !== "erased" && <DangerZone c={c} isAdmin={isAdmin} />}
        </aside>
      </div>
    </section>
  );
}
