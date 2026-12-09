import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  createNumber,
  getProfile,
  getReference,
  listNumbers,
  putProfile,
  updateNumber,
  type ComplianceProfile,
  type HeaderStatus,
  type KycStatus,
  type PhoneNumber,
} from "../../api/compliance";
import { addSuppression, listSuppressions, removeSuppression } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  SearchBox,
  Select,
  StatusPill,
} from "../../components/kit";
import { dateTime } from "../../lib/format";

const hhmm = (v: string | null | undefined) => (v ? v.slice(0, 5) : "");
const orNull = (s: string) => (s.trim() ? s.trim() : null);
const KYC: KycStatus[] = ["not_started", "submitted", "approved", "rejected"];

function ProfileForm({ profile, canEdit }: { profile: ComplianceProfile; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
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
    onSuccess: (saved) => qc.setQueryData(["compliance-profile"], saved),
  });
  const text = (key: "kyc_reference" | "a2p_declaration_ref" | "dlt_pe_id" | "dlt_tm_id", hint?: string) => (
    <Field label={t(`compliance.f.${key}`)} hint={hint}>
      {(props) => <Input {...props} value={p[key] ?? ""} onChange={(e) => set(key, e.target.value)} />}
    </Field>
  );
  return (
    <form
      aria-label={t("compliance.profile")}
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <Field label={t("compliance.f.kyc_status")}>
          {(props) => (
            <Select {...props} value={p.kyc_status} onChange={(e) => set("kyc_status", e.target.value as KycStatus)}>
              {KYC.map((k) => (
                <option key={k} value={k}>
                  {t(`compliance.kyc.${k}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("compliance.f.kyc_document_type")}>
          {(props) => (
            <Select
              {...props}
              value={p.kyc_document_type ?? ""}
              onChange={(e) => set("kyc_document_type", (e.target.value || null) as ComplianceProfile["kyc_document_type"])}
            >
              <option value="">—</option>
              {(["gst", "cin", "udyam"] as const).map((d) => (
                <option key={d} value={d}>
                  {t(`compliance.docs.${d}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {text("kyc_reference")}
      </fieldset>
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <Field label={t("compliance.f.a2p")} hint={t("compliance.f.a2pHint")}>
          {(props) => (
            <Select
              {...props}
              value={p.a2p_declaration_status}
              onChange={(e) => set("a2p_declaration_status", e.target.value as ComplianceProfile["a2p_declaration_status"])}
            >
              <option value="not_declared">{t("compliance.notDeclared")}</option>
              <option value="confirmed">{t("compliance.declared")}</option>
            </Select>
          )}
        </Field>
        <Field label={t("compliance.f.declaredOn")}>
          {(props) => <Input {...props} type="date" value={p.a2p_declared_at} onChange={(e) => set("a2p_declared_at", e.target.value)} />}
        </Field>
        {text("a2p_declaration_ref")}
        {text("dlt_pe_id", t("compliance.f.peHint"))}
        {text("dlt_tm_id")}
      </fieldset>
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <div className="self-end pb-2">
          <Checkbox label={t("compliance.f.bfsi")} checked={p.is_bfsi} onChange={(e) => set("is_bfsi", e.target.checked)} />
        </div>
        {p.is_bfsi && (
          <Field label={t("compliance.f.regulator")}>
            {(props) => (
              <Select
                {...props}
                value={p.bfsi_regulator ?? ""}
                onChange={(e) => set("bfsi_regulator", (e.target.value || null) as ComplianceProfile["bfsi_regulator"])}
              >
                <option value="">—</option>
                {(["rbi", "irdai", "sebi", "pfrda"] as const).map((r) => (
                  <option key={r} value={r}>
                    {r.toUpperCase()}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
      </fieldset>
      <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-3">
        <Field label={t("compliance.f.hoursFrom")} hint={t("compliance.f.hoursHint")}>
          {(props) => <Input {...props} type="time" value={p.calling_window_start} onChange={(e) => set("calling_window_start", e.target.value)} />}
        </Field>
        <Field label={t("compliance.f.hoursTo")}>
          {(props) => <Input {...props} type="time" value={p.calling_window_end} onChange={(e) => set("calling_window_end", e.target.value)} />}
        </Field>
      </fieldset>
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
      {save.isSuccess && <Notice tone="ok" lines={[t("org.saved")]} />}
      {canEdit ? (
        <div>
          <Button type="submit" disabled={save.isPending}>
            {t("compliance.saveProfile")}
          </Button>
        </div>
      ) : (
        <p className="text-xs text-muted">{t("compliance.adminOnly")}</p>
      )}
    </form>
  );
}

function NumberRow({ n, canEdit }: { n: PhoneNumber; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const update = useMutation({
    mutationFn: (body: Parameters<typeof updateNumber>[1]) => updateNumber(n.id, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["phone-numbers"] }),
  });
  return (
    <tr className="border-t border-line align-top">
      <td className="px-4 py-2.5">
        <p className="font-medium tabular-nums">{n.e164}</p>
        <p className="text-xs text-muted">{n.label || t(`compliance.series.${n.series}`)}</p>
        {update.isError && <p className="text-xs text-bad">{errorLines(update.error).join(" ")}</p>}
      </td>
      <td className="px-4 py-2.5 text-xs">
        {t(`compliance.series.${n.series}`)}
        <p className="text-muted">{t("compliance.allowed", { list: n.allowed_categories.join(", ") || "—" })}</p>
      </td>
      <td className="px-4 py-2.5">
        {canEdit && n.dlt_header_status !== "not_required" ? (
          <Select
            aria-label={t("compliance.headerFor", { number: n.e164 })}
            className="h-8 w-auto text-xs"
            value={n.dlt_header_status}
            onChange={(e) => update.mutate({ dlt_header_status: e.target.value as HeaderStatus })}
          >
            {(["pending", "approved", "rejected"] as const).map((s) => (
              <option key={s} value={s}>
                {t(`compliance.header.${s}`)}
              </option>
            ))}
          </Select>
        ) : (
          <StatusPill tone={n.dlt_header_status === "approved" || n.dlt_header_status === "not_required" ? "ok" : "warn"}>
            {t(`compliance.header.${n.dlt_header_status}`)}
          </StatusPill>
        )}
      </td>
      <td className="px-4 py-2.5">
        {canEdit ? (
          <Checkbox label={t("compliance.declared")} checked={n.a2p_declared} onChange={(e) => update.mutate({ a2p_declared: e.target.checked })} />
        ) : (
          <StatusPill tone={n.a2p_declared ? "ok" : "warn"}>{n.a2p_declared ? t("compliance.declared") : t("compliance.notDeclared")}</StatusPill>
        )}
      </td>
      <td className="px-4 py-2.5 text-right">
        {canEdit ? (
          <Button size="sm" variant="secondary" onClick={() => update.mutate({ status: n.status === "active" ? "inactive" : "active" })} disabled={update.isPending}>
            {n.status === "active" ? t("compliance.deactivate") : t("compliance.activate")}
          </Button>
        ) : (
          <StatusPill tone={n.status === "active" ? "ok" : "neutral"}>{t(`values.${n.status}`, { defaultValue: n.status })}</StatusPill>
        )}
      </td>
    </tr>
  );
}

function Numbers({ canEdit }: { canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [declared, setDeclared] = useState(false);
  const add = useMutation({
    mutationFn: () => createNumber({ number, label, a2p_declared: declared }),
    onSuccess: () => {
      setNumber("");
      setLabel("");
      void qc.invalidateQueries({ queryKey: ["phone-numbers"] });
    },
  });
  return (
    <Card title={t("compliance.numbers")} bodyClassName="p-0">
      <p className="px-5 pt-4 text-sm text-muted">{t("compliance.numbersHelp")}</p>
      {numbers.isPending ? (
        <div className="p-5">
          <LoadingBlock rows={2} />
        </div>
      ) : numbers.isError ? (
        <div className="p-5">
          <ErrorState error={numbers.error} onRetry={() => void numbers.refetch()} />
        </div>
      ) : numbers.data.length === 0 ? (
        <div className="p-5">
          <EmptyState title={t("compliance.noNumbers")} />
        </div>
      ) : (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">{t("compliance.numbers")}</caption>
            <thead className="bg-surface-2 text-left text-xs text-muted">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">{t("compliance.number")}</th>
                <th scope="col" className="px-4 py-2.5 font-medium">{t("compliance.seriesTitle")}</th>
                <th scope="col" className="px-4 py-2.5 font-medium">{t("compliance.dltHeader")}</th>
                <th scope="col" className="px-4 py-2.5 font-medium">A2P</th>
                <th scope="col" className="px-4 py-2.5">
                  <span className="sr-only">{t("compliance.actions")}</span>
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
          aria-label={t("compliance.addNumber")}
          className="flex flex-col gap-3 border-t border-line bg-surface-2/40 p-5"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <p className="text-sm font-medium">{t("compliance.addNumber")}</p>
          <div className="grid items-start gap-4 sm:grid-cols-[1fr_1fr_auto]">
            <Field label={t("compliance.number")}>{(p) => <Input {...p} value={number} required placeholder="1601234567" onChange={(e) => setNumber(e.target.value)} />}</Field>
            <Field label={t("compliance.label")}>{(p) => <Input {...p} value={label} placeholder={t("compliance.labelExample")} onChange={(e) => setLabel(e.target.value)} />}</Field>
            <Button type="submit" className="sm:mt-[26px]" disabled={add.isPending || !number.trim()}>
              {t("compliance.addNumber")}
            </Button>
          </div>
          <Checkbox label={t("compliance.declaredToOperator")} checked={declared} onChange={(e) => setDeclared(e.target.checked)} />
          <Notice tone="bad" lines={add.isError ? errorLines(add.error) : []} />
        </form>
      )}
    </Card>
  );
}

function Suppressions({ canEdit, isAdmin }: { canEdit: boolean; isAdmin: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const list = useQuery({ queryKey: ["suppressions", search], queryFn: () => listSuppressions(search) });
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState<"opt_out" | "complaint" | "manual">("manual");
  const [note, setNote] = useState("");
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["suppressions"] });
    void qc.invalidateQueries({ queryKey: ["contacts"] });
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
    <Card title={t("compliance.dnc")}>
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{t("compliance.dncHelp")}</p>
        <SearchBox label={t("compliance.searchNumbers")} placeholder={t("compliance.searchNumbers")} value={search} onSearch={setSearch} />
        {list.isPending ? (
          <LoadingBlock rows={2} />
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        ) : list.data.items.length === 0 ? (
          <p className="text-sm text-muted">{t("compliance.noSuppressions")}</p>
        ) : (
          <ul className="divide-y divide-line rounded-card border border-line">
            {list.data.items.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                <div>
                  <p className="text-sm font-medium tabular-nums">{s.phone_e164}</p>
                  <p className="text-xs text-muted">
                    {t(`compliance.reasons.${s.reason}`)} · {dateTime(s.created_at)}
                    {s.note ? ` · ${s.note}` : ""}
                  </p>
                </div>
                {isAdmin && ["manual", "opt_out", "invalid"].includes(s.reason) && (
                  <Button size="sm" variant="ghost" onClick={() => remove.mutate(s.id)} disabled={remove.isPending}>
                    {t("common.remove")}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        <Notice tone="bad" lines={remove.isError ? errorLines(remove.error) : []} />
        {canEdit && (
          <form
            aria-label={t("compliance.addDnc")}
            className="flex flex-col gap-3 rounded-card bg-surface-2/40 p-4"
            onSubmit={(e) => {
              e.preventDefault();
              add.mutate();
            }}
          >
            <p className="text-sm font-medium">{t("compliance.addDnc")}</p>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label={t("contacts.phone")}>{(p) => <Input {...p} value={phone} required onChange={(e) => setPhone(e.target.value)} />}</Field>
              <Field label={t("compliance.reason")}>
                {(p) => (
                  <Select {...p} value={reason} onChange={(e) => setReason(e.target.value as typeof reason)}>
                    <option value="manual">{t("compliance.reasons.manual")}</option>
                    <option value="opt_out">{t("compliance.reasons.opt_out")}</option>
                    <option value="complaint">{t("compliance.reasons.complaint")}</option>
                  </Select>
                )}
              </Field>
              <Field label={t("compliance.note")}>{(p) => <Input {...p} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
            </div>
            <Notice tone="bad" lines={add.isError ? errorLines(add.error) : []} />
            {add.isSuccess && <Notice tone="ok" lines={[t("compliance.added", { consents: add.data.consents_revoked, calls: add.data.calls_cancelled })]} />}
            <div className="flex justify-end">
              <Button type="submit" disabled={add.isPending || !phone.trim()}>
                {t("compliance.addNumberShort")}
              </Button>
            </div>
          </form>
        )}
      </div>
    </Card>
  );
}

export function CompliancePage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const profile = useQuery({ queryKey: ["compliance-profile"], queryFn: getProfile });
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  return (
    <>
      <PageHeader title={t("compliance.title")} subtitle={t("compliance.subtitle")} />
      <div className="flex flex-col gap-6">
        {reference.data && (
          <Notice
            tone="info"
            title={t("compliance.rules")}
            lines={[
              t("compliance.rulesBody", {
                start: reference.data.platform_window.start,
                end: reference.data.platform_window.end,
                promo: reference.data.consent_validity.promotional_days,
                service: reference.data.consent_validity.service_days,
              }),
            ]}
          />
        )}
        <Card title={t("compliance.profile")}>
          {profile.isPending ? (
            <LoadingBlock rows={4} />
          ) : profile.isError ? (
            <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />
          ) : (
            <ProfileForm key={profile.data.updated_at ?? "new"} profile={profile.data} canEdit={isAdmin} />
          )}
        </Card>
        <Numbers canEdit={isAdmin} />
        <Suppressions canEdit={canEdit} isAdmin={isAdmin} />
      </div>
    </>
  );
}
