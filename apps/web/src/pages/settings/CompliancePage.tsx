import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  createNumber,
  getProfile,
  getReference,
  KYC_LABELS,
  listNumbers,
  putProfile,
  SERIES_LABELS,
  updateNumber,
  type ComplianceProfile,
  type HeaderStatus,
  type KycStatus,
  type PhoneNumber,
} from "../../api/compliance";
import { addSuppression, listSuppressions, removeSuppression, type Suppression } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { controlClass, SelectField, TextField } from "../../components/ui/Field";
import { formatDateTime } from "../contacts/tags";

const hhmm = (t: string | null | undefined) => (t ? t.slice(0, 5) : "");
const orNull = (s: string) => (s.trim() ? s.trim() : null);

function ProfileForm({ profile, canEdit }: { profile: ComplianceProfile; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [p, setP] = useState({
    ...profile,
    a2p_declared_at: profile.a2p_declared_at ? profile.a2p_declared_at.slice(0, 10) : "",
    calling_window_start: hhmm(profile.calling_window_start),
    calling_window_end: hhmm(profile.calling_window_end),
  });
  const set = <K extends keyof typeof p>(k: K, v: (typeof p)[K]) => setP((x) => ({ ...x, [k]: v }));
  const save = useMutation({
    mutationFn: () =>
      putProfile({
        kyc_status: p.kyc_status,
        kyc_document_type: p.kyc_document_type,
        kyc_reference: orNull(p.kyc_reference ?? ""),
        a2p_declaration_status: p.a2p_declaration_status,
        a2p_declared_at: p.a2p_declared_at || null,
        a2p_declaration_ref: orNull(p.a2p_declaration_ref ?? ""),
        dlt_pe_id: orNull(p.dlt_pe_id ?? ""),
        dlt_tm_id: orNull(p.dlt_tm_id ?? ""),
        is_bfsi: p.is_bfsi,
        bfsi_regulator: p.is_bfsi ? p.bfsi_regulator : null,
        calling_window_start: p.calling_window_start || null,
        calling_window_end: p.calling_window_end || null,
      }),
    onSuccess: (saved) => queryClient.setQueryData(["compliance-profile"], saved),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <form onSubmit={submit} aria-label="Compliance profile" className="flex flex-col gap-5">
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <SelectField label="KYC status" value={p.kyc_status} onChange={(e) => set("kyc_status", e.target.value as KycStatus)}>
          {(Object.keys(KYC_LABELS) as KycStatus[]).map((k) => (
            <option key={k} value={k}>
              {KYC_LABELS[k]}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="KYC document"
          value={p.kyc_document_type ?? ""}
          onChange={(e) => set("kyc_document_type", (e.target.value || null) as ComplianceProfile["kyc_document_type"])}
        >
          <option value="">—</option>
          <option value="gst">GST certificate</option>
          <option value="cin">Certificate of incorporation (CIN)</option>
          <option value="udyam">Udyam registration</option>
        </SelectField>
        <TextField
          label="Document number"
          value={p.kyc_reference ?? ""}
          onChange={(e) => set("kyc_reference", e.target.value)}
        />
      </fieldset>
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <SelectField
          label="Telemarketing (A2P) declaration"
          value={p.a2p_declaration_status}
          onChange={(e) => set("a2p_declaration_status", e.target.value as ComplianceProfile["a2p_declaration_status"])}
          hint="Your declaration to the telecom operator that you make commercial calls"
        >
          <option value="not_declared">Not declared</option>
          <option value="confirmed">Declared</option>
        </SelectField>
        <TextField
          label="Declared on"
          type="date"
          value={p.a2p_declared_at}
          onChange={(e) => set("a2p_declared_at", e.target.value)}
        />
        <TextField
          label="Declaration reference"
          value={p.a2p_declaration_ref ?? ""}
          onChange={(e) => set("a2p_declaration_ref", e.target.value)}
        />
        <TextField
          label="DLT Principal Entity ID"
          value={p.dlt_pe_id ?? ""}
          onChange={(e) => set("dlt_pe_id", e.target.value)}
          hint="Needed for promotional (140) calls"
        />
        <TextField label="DLT Telemarketer ID" value={p.dlt_tm_id ?? ""} onChange={(e) => set("dlt_tm_id", e.target.value)} />
      </fieldset>
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <input type="checkbox" checked={p.is_bfsi} onChange={(e) => set("is_bfsi", e.target.checked)} />
          We are a regulated BFSI entity
        </label>
        {p.is_bfsi && (
          <SelectField
            label="Regulator"
            value={p.bfsi_regulator ?? ""}
            onChange={(e) => set("bfsi_regulator", (e.target.value || null) as ComplianceProfile["bfsi_regulator"])}
          >
            <option value="">—</option>
            <option value="rbi">RBI</option>
            <option value="irdai">IRDAI</option>
            <option value="sebi">SEBI</option>
            <option value="pfrda">PFRDA</option>
          </SelectField>
        )}
      </fieldset>
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <TextField
          label="Our calling hours: from"
          type="time"
          value={p.calling_window_start}
          onChange={(e) => set("calling_window_start", e.target.value)}
          hint="Optional. Never wider than the platform's 09:00–21:00."
        />
        <TextField
          label="to"
          type="time"
          value={p.calling_window_end}
          onChange={(e) => set("calling_window_end", e.target.value)}
        />
      </fieldset>
      {save.isError && <ErrorAlert lines={errorLines(save.error)} />}
      {save.isSuccess && <Alert tone="ok">Saved.</Alert>}
      {canEdit ? (
        <div>
          <Button type="submit" variant="primary" disabled={save.isPending}>
            Save profile
          </Button>
        </div>
      ) : (
        <p className="text-xs text-muted">Only admins can change the compliance profile.</p>
      )}
    </form>
  );
}

const HEADER_LABELS: Record<HeaderStatus, string> = {
  not_required: "Not required",
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
};

function NumberRow({ n, canEdit }: { n: PhoneNumber; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const update = useMutation({
    mutationFn: (body: Parameters<typeof updateNumber>[1]) => updateNumber(n.id, body),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["phone-numbers"] }),
  });
  return (
    <tr className={table.tr}>
      <td className={table.td}>
        <p className="font-medium">{n.e164}</p>
        <p className="text-xs text-muted">{n.label || SERIES_LABELS[n.series]}</p>
        {update.isError && <p className="text-xs text-bad">{errorLines(update.error).join(" ")}</p>}
      </td>
      <td className={`${table.td} text-xs`}>
        {SERIES_LABELS[n.series]}
        <p className="text-muted">Allowed: {n.allowed_categories.join(", ") || "none"}</p>
      </td>
      <td className={table.td}>
        {canEdit && n.dlt_header_status !== "not_required" ? (
          <select
            aria-label={`DLT header status for ${n.e164}`}
            value={n.dlt_header_status}
            onChange={(e) => update.mutate({ dlt_header_status: e.target.value as HeaderStatus })}
            className="h-8 rounded-md border border-line bg-surface px-2 text-xs"
          >
            {(["pending", "approved", "rejected"] as const).map((s) => (
              <option key={s} value={s}>
                {HEADER_LABELS[s]}
              </option>
            ))}
          </select>
        ) : (
          <Badge tone={n.dlt_header_status === "approved" || n.dlt_header_status === "not_required" ? "ok" : "warn"}>
            {HEADER_LABELS[n.dlt_header_status]}
          </Badge>
        )}
      </td>
      <td className={table.td}>
        {canEdit ? (
          <label className="flex items-center gap-1.5 text-xs">
            <input
              type="checkbox"
              checked={n.a2p_declared}
              onChange={(e) => update.mutate({ a2p_declared: e.target.checked })}
            />
            Declared
          </label>
        ) : (
          <Badge tone={n.a2p_declared ? "ok" : "warn"}>{n.a2p_declared ? "Declared" : "Not declared"}</Badge>
        )}
      </td>
      <td className={`${table.td} text-right`}>
        {canEdit ? (
          <Button
            size="sm"
            onClick={() => update.mutate({ status: n.status === "active" ? "inactive" : "active" })}
            disabled={update.isPending}
          >
            {n.status === "active" ? "Deactivate" : "Activate"}
          </Button>
        ) : (
          <Badge tone={n.status === "active" ? "ok" : "neutral"}>{n.status}</Badge>
        )}
      </td>
    </tr>
  );
}

function Numbers({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [declared, setDeclared] = useState(false);
  const add = useMutation({
    mutationFn: () => createNumber({ number, label, a2p_declared: declared }),
    onSuccess: () => {
      setNumber("");
      setLabel("");
      void queryClient.invalidateQueries({ queryKey: ["phone-numbers"] });
    },
  });
  return (
    <Panel
      flush
      icon="phone"
      title="Calling numbers"
      description="The number your calls come from decides what you may call about: 140 numbers for promotional calls, 1600/1601 numbers for service and transactional calls. Ordinary mobile numbers cannot be used."
    >
      {numbers.isPending ? (
        <Skeleton className="m-5 h-10" />
      ) : numbers.isError ? (
        <div className="p-5">
          <ErrorAlert lines={errorLines(numbers.error)} />
        </div>
      ) : numbers.data.length === 0 ? (
        <EmptyState compact icon="phone" title="No calling numbers yet." />
      ) : (
        <div className={table.wrap}>
          <table className={table.table}>
            <thead className={table.thead}>
              <tr>
                <th className={table.th}>Number</th>
                <th className={table.th}>Series</th>
                <th className={table.th}>DLT header</th>
                <th className={table.th}>A2P</th>
                <th className={table.th}>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {numbers.data.map((n) => (
                <NumberRow key={n.id} n={n} canEdit={canEdit} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canEdit && (
        <form
          aria-label="Add a calling number"
          className="flex flex-col gap-3 border-t border-line bg-surface-2/40 p-5"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <p className="text-sm font-medium">Add a calling number</p>
          <div className="grid items-start gap-4 sm:grid-cols-[1fr_1fr_auto]">
            <TextField
              label="Number"
              value={number}
              onChange={(e) => setNumber(e.target.value)}
              placeholder="1601234567"
              required
            />
            <TextField label="Label" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Sales line" />
            <Button type="submit" className="sm:mt-[22px]" disabled={add.isPending || !number.trim()}>
              Add number
            </Button>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={declared} onChange={(e) => setDeclared(e.target.checked)} />
            Declared to the operator for A2P calling
          </label>
          {add.isError && <ErrorAlert lines={errorLines(add.error)} />}
        </form>
      )}
    </Panel>
  );
}

const SUPPRESSION_LABELS: Record<Suppression["reason"], string> = {
  opt_out: "Opted out",
  complaint: "Complaint",
  manual: "Added manually",
  erasure: "Data erased",
  invalid: "Invalid number",
};

function Suppressions({ canEdit, isAdmin }: { canEdit: boolean; isAdmin: boolean }) {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const list = useQuery({ queryKey: ["suppressions", search], queryFn: () => listSuppressions(search) });
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState<"opt_out" | "complaint" | "manual">("manual");
  const [note, setNote] = useState("");
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["suppressions"] });
    void queryClient.invalidateQueries({ queryKey: ["contacts"] });
  };
  const add = useMutation({
    mutationFn: () => addSuppression({ phone, reason, note }),
    onSuccess: () => {
      setPhone("");
      setNote("");
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: removeSuppression, onSuccess: refresh });
  return (
    <Panel
      icon="shield"
      title="Do-not-call list"
      description="Numbers here are never called by any campaign. Opt-outs from calls land here automatically."
      bodyClassName="flex flex-col gap-4"
    >
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setSearch(q.trim());
        }}
      >
        <input
          aria-label="Search numbers"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search a number"
          className={`${controlClass} max-w-xs`}
        />
        <Button type="submit">Search</Button>
      </form>
      {list.isPending ? (
        <Skeleton className="h-10" />
      ) : list.isError ? (
        <ErrorAlert lines={errorLines(list.error)} />
      ) : list.data.items.length === 0 ? (
        <p className="text-sm text-muted">No numbers.</p>
      ) : (
        <ul className="divide-y divide-line rounded-lg border border-line">
          {list.data.items.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
              <div>
                <p className="text-sm font-medium">{s.phone_e164}</p>
                <p className="text-xs text-muted">
                  {SUPPRESSION_LABELS[s.reason]} · {formatDateTime(s.created_at)}
                  {s.note ? ` · ${s.note}` : ""}
                </p>
              </div>
              {isAdmin && ["manual", "opt_out", "invalid"].includes(s.reason) && (
                <Button size="sm" variant="ghost" onClick={() => remove.mutate(s.id)} disabled={remove.isPending}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {remove.isError && <ErrorAlert lines={errorLines(remove.error)} />}
      {canEdit && (
        <form
          aria-label="Add to do-not-call list"
          className="flex flex-col gap-3 rounded-lg bg-surface-2/40 p-4"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <p className="text-sm font-medium">Add a number</p>
          <div className="grid gap-4 sm:grid-cols-3">
            <TextField label="Phone number" value={phone} onChange={(e) => setPhone(e.target.value)} required />
            <SelectField
              label="Reason"
              value={reason}
              onChange={(e) => setReason(e.target.value as typeof reason)}
            >
              <option value="manual">Added manually</option>
              <option value="opt_out">Asked not to be called</option>
              <option value="complaint">Complaint</option>
            </SelectField>
            <TextField label="Note" value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          {add.isError && <ErrorAlert lines={errorLines(add.error)} />}
          {add.isSuccess && (
            <Alert tone="ok">
              Added. {add.data.consents_revoked} consent(s) revoked, {add.data.calls_cancelled} queued call(s) cancelled.
            </Alert>
          )}
          <div className="flex justify-end">
            <Button type="submit" disabled={add.isPending || !phone.trim()}>
              Add number
            </Button>
          </div>
        </form>
      )}
    </Panel>
  );
}

export function CompliancePage() {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const profile = useQuery({ queryKey: ["compliance-profile"], queryFn: getProfile });
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  return (
    <section aria-labelledby="compliance-title" className="flex flex-col gap-6">
      <PageHeader
        id="compliance-title"
        title="Compliance"
        description="Campaigns only start when these are in place. Indian telemarketing rules (TRAI TCCCPR) apply to every call."
      />
      {reference.data && (
        <Alert tone="info" title="Platform rules">
          Calls only between {reference.data.platform_window.start} and {reference.data.platform_window.end} in the
          contact's time zone. Consent lasts {reference.data.consent_validity.promotional_days} days for promotional
          calls and {reference.data.consent_validity.service_days} days for service calls. Promotional calls are blocked
          while the national DND registry cannot be checked.
        </Alert>
      )}
      <Panel title="Business profile" icon="building">
        {profile.isPending ? (
          <Skeleton className="h-32" />
        ) : profile.isError ? (
          <ErrorAlert lines={errorLines(profile.error)} />
        ) : (
          <ProfileForm key={profile.data.updated_at ?? "new"} profile={profile.data} canEdit={isAdmin} />
        )}
      </Panel>
      <Numbers canEdit={isAdmin} />
      <Suppressions canEdit={canEdit} isAdmin={isAdmin} />
    </section>
  );
}
