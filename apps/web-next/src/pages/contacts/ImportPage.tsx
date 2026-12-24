import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Download } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { errorLines, saveBlob } from "../../api/client";
import { getReference } from "../../api/compliance";
import {
  confirmImport,
  downloadImportErrors,
  getImport,
  IMPORT_TARGETS,
  previewImport,
  uploadImport,
  type ColumnMapping,
  type ConsentSource,
  type ImportPreview,
  type Purpose,
  type UploadedImport,
} from "../../api/contacts";
import {
  Button,
  ButtonLink,
  Card,
  Checkbox,
  ChipInput,
  DropArea,
  Field,
  Input,
  Notice,
  PageHeader,
  Select,
  StatTile,
  StatusPill,
  Stepper,
} from "../../components/kit";
import { fieldKey } from "../../lib/tags";
import { PURPOSES } from "./ContactsPage";

const MAX_MB = 10;
const SOURCES: ConsentSource[] = ["web_form", "ivr", "paper", "verbal_recorded", "dlt", "import", "other"];
const ACTION_TONES = { create: "ok", update: "ok", skip: "warn", error: "bad" } as const;

function UploadStep({ onUploaded }: { onUploaded: (u: UploadedImport) => void }) {
  const { t } = useTranslation();
  const [tooBig, setTooBig] = useState(false);
  const upload = useMutation({ mutationFn: uploadImport, onSuccess: onUploaded });
  return (
    <Card>
      <div className="flex flex-col gap-4">
        <DropArea
          title={t("import.drop")}
          hint={t("import.uploadHelp", { mb: MAX_MB })}
          choose={t("import.file")}
          busy={upload.isPending}
          busyLabel={t("import.reading")}
          accept=".csv,.xlsx"
          onFiles={([file]) => {
            if (!file) return;
            const big = file.size > MAX_MB * 1024 * 1024;
            setTooBig(big);
            if (!big) upload.mutate(file);
          }}
        />
        <Notice tone="bad" lines={tooBig ? [t("import.tooBig", { mb: MAX_MB })] : upload.isError ? errorLines(upload.error) : []} />
      </div>
    </Card>
  );
}

function MappingStep({ upload, onPreview }: { upload: UploadedImport; onPreview: (m: ColumnMapping, p: ImportPreview) => void }) {
  const { t } = useTranslation();
  const [fields, setFields] = useState<ColumnMapping["fields"]>(upload.suggested_mapping?.fields ?? {});
  const [keepOthers, setKeepOthers] = useState(true);
  const used = new Set(Object.values(fields));
  const mapping: ColumnMapping = {
    fields,
    custom_fields: keepOthers ? Object.fromEntries(upload.columns.filter((c) => !used.has(c)).map((c) => [fieldKey(c), c])) : {},
  };
  const preview = useMutation({ mutationFn: () => previewImport(upload.id, mapping, "skip"), onSuccess: (p) => onPreview(mapping, p) });
  return (
    <Card>
      <div className="flex flex-col gap-5">
        <p className="text-sm">{t("import.fileSummary", { name: upload.filename, rows: upload.rows_total, cols: upload.columns.length })}</p>
        <div className="grid gap-4 sm:grid-cols-2">
          {IMPORT_TARGETS.map((target) => (
            <Field key={target.key} label={t(`import.targets.${target.key}`)}>
              {(p) => (
                <Select
                  {...p}
                  value={fields[target.key] ?? ""}
                  onChange={(e) =>
                    setFields(
                      (f) => Object.fromEntries(Object.entries({ ...f, [target.key]: e.target.value }).filter(([, col]) => col)) as ColumnMapping["fields"],
                    )
                  }
                >
                  <option value="">{t("import.notInFile")}</option>
                  {upload.columns.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Checkbox label={t("import.keepOthers")} checked={keepOthers} onChange={(e) => setKeepOthers(e.target.checked)} />
          {keepOthers && Object.keys(mapping.custom_fields).length > 0 && (
            <span className="text-sm text-muted">({Object.keys(mapping.custom_fields).join(", ")})</span>
          )}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <caption className="mb-1 text-left text-muted">{t("import.firstRows")}</caption>
            <thead>
              <tr>
                {upload.columns.map((c) => (
                  <th key={c} scope="col" className="border-b border-line px-2 py-1 text-left font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {upload.sample.map((row, i) => (
                <tr key={i}>
                  {upload.columns.map((c, j) => (
                    <td key={c} className="border-b border-line px-2 py-1 text-muted">
                      {row[j] ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Notice tone="bad" lines={preview.isError ? errorLines(preview.error) : []} />
        <div>
          <Button disabled={!fields.phone || preview.isPending} onClick={() => preview.mutate()}>
            {preview.isPending ? t("import.checking") : t("import.check")}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function ConfirmStep({
  upload,
  mapping,
  initial,
  onConfirmed,
}: {
  upload: UploadedImport;
  mapping: ColumnMapping;
  initial: ImportPreview;
  onConfirmed: () => void;
}) {
  const { t } = useTranslation();
  const [onDuplicate, setOnDuplicate] = useState<"skip" | "update">("skip");
  const [tags, setTags] = useState<string[]>([]);
  const [withConsent, setWithConsent] = useState(false);
  const [purpose, setPurpose] = useState<Purpose>("service");
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  const valid = reference.data?.consent_validity;
  const lastDays = purpose === "service" ? valid?.service_days : purpose === "promotional" ? valid?.promotional_days : undefined;
  const lasts = lastDays ? t("import.consentLasts", { count: lastDays }) : undefined;
  const [source, setSource] = useState<ConsentSource>("web_form");
  const [evidence, setEvidence] = useState("");
  const [dlt, setDlt] = useState(false);
  const preview = useQuery({
    queryKey: ["import-preview", upload.id, onDuplicate],
    queryFn: () => previewImport(upload.id, mapping, onDuplicate),
    initialData: onDuplicate === "skip" ? initial : undefined,
  });
  const confirm = useMutation({
    mutationFn: () =>
      confirmImport(upload.id, {
        mapping,
        on_duplicate: onDuplicate,
        tags,
        consent: withConsent ? { purpose, source, evidence_ref: evidence, dlt_registered: dlt } : null,
      }),
    onSuccess: onConfirmed,
  });
  const counts = preview.data?.counts;
  const willImport = counts ? counts.create + counts.update : 0;
  const bad = preview.data?.rows.filter((r) => r.errors.length > 0) ?? [];
  return (
    <Card>
      <div className="flex flex-col gap-5">
        {counts && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatTile label={t("import.new")} value={counts.create} />
            <StatTile label={t("import.updates")} value={counts.update} />
            <StatTile label={t("import.skipped")} value={counts.skip} />
            <StatTile label={t("import.errors")} value={counts.error} />
          </div>
        )}
        {bad.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="mb-1 text-left text-xs text-muted">{t("import.badRows", { count: preview.data?.rows.length ?? 0 })}</caption>
              <thead className="text-left text-xs text-muted">
                <tr>
                  <th className="px-2 py-1 font-medium">{t("import.row")}</th>
                  <th className="px-2 py-1 font-medium">{t("contacts.phone")}</th>
                  <th className="px-2 py-1 font-medium">{t("import.result")}</th>
                  <th className="px-2 py-1 font-medium">{t("import.problem")}</th>
                </tr>
              </thead>
              <tbody>
                {bad.map((r) => (
                  <tr key={r.row} className="border-t border-line">
                    <td className="px-2 py-1.5">{r.row}</td>
                    <td className="px-2 py-1.5">{r.phone ?? "—"}</td>
                    <td className="px-2 py-1.5">
                      <StatusPill tone={ACTION_TONES[r.action]}>{t(`import.actions.${r.action}`)}</StatusPill>
                    </td>
                    <td className="px-2 py-1.5">{r.errors.join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("import.duplicates")}>
            {(p) => (
              <Select {...p} value={onDuplicate} onChange={(e) => setOnDuplicate(e.target.value as "skip" | "update")}>
                <option value="skip">{t("import.skipThem")}</option>
                <option value="update">{t("import.updateThem")}</option>
              </Select>
            )}
          </Field>
          <ChipInput label={t("import.addTags")} hint={t("import.addTagsHint")} items={tags} onChange={setTags} max={20} />
        </div>
        <fieldset className="flex flex-col gap-3 rounded-card border border-line p-4">
          <legend className="px-1 text-[13px] font-medium">{t("contacts.consent")}</legend>
          <Checkbox label={t("import.everyoneConsented")} checked={withConsent} onChange={(e) => setWithConsent(e.target.checked)} />
          {withConsent ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("contact.purpose")} hint={lasts}>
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
              <Field label={t("contact.evidence")} hint={t("import.evidenceHint")}>
                {(p) => <Input {...p} value={evidence} onChange={(e) => setEvidence(e.target.value)} />}
              </Field>
              <div className="self-end pb-2">
                <Checkbox label={t("contact.dltShort")} checked={dlt} onChange={(e) => setDlt(e.target.checked)} />
              </div>
            </div>
          ) : (
            <p className="text-xs text-muted">{t("import.noConsent")}</p>
          )}
        </fieldset>
        <Notice tone="bad" lines={confirm.isError ? errorLines(confirm.error) : []} />
        <div>
          <Button disabled={confirm.isPending || willImport === 0 || (withConsent && !evidence.trim())} onClick={() => confirm.mutate()}>
            {t("import.importN", { count: willImport })}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function DoneStep({ id }: { id: string }) {
  const { t } = useTranslation();
  const imp = useQuery({
    queryKey: ["contact-import", id],
    queryFn: () => getImport(id),
    refetchInterval: (q) => (q.state.data && ["completed", "failed"].includes(q.state.data.status) ? false : 2000),
  });
  const download = useMutation({ mutationFn: () => downloadImportErrors(id), onSuccess: (blob) => saveBlob(blob, "import-errors.csv") });
  const d = imp.data;
  if (!d || d.status === "importing" || d.status === "uploaded") {
    return (
      <Card>
        <p className="text-sm" role="status">
          {t("import.importing")}
        </p>
      </Card>
    );
  }
  return (
    <Card>
      <div className="flex flex-col gap-4">
        {d.status === "failed" ? (
          <Notice tone="bad" title={t("import.failed")} lines={[d.error ?? t("analysis.unknownError")]} />
        ) : (
          <Notice
            tone="ok"
            title={t("import.finished")}
            lines={[t("import.finishedLine", { created: d.rows_created, updated: d.rows_updated, skipped: d.rows_skipped, failed: d.rows_failed })]}
          />
        )}
        {d.has_error_report && <p className="text-sm text-muted">{t("import.reportKept")}</p>}
        <div className="flex flex-wrap gap-2">
          {d.has_error_report && (
            <Button variant="secondary" icon={<Download className="size-4" aria-hidden />} onClick={() => download.mutate()} disabled={download.isPending}>
              {t("import.downloadErrors")}
            </Button>
          )}
          <ButtonLink to="/contacts">{t("import.goContacts")}</ButtonLink>
        </div>
        <Notice tone="bad" lines={download.isError ? errorLines(download.error) : []} />
      </div>
    </Card>
  );
}

export function ImportPage() {
  const { t } = useTranslation();
  const [upload, setUpload] = useState<UploadedImport | null>(null);
  const [checked, setChecked] = useState<{ mapping: ColumnMapping; preview: ImportPreview } | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const step = confirmed ? 3 : checked ? 2 : upload ? 1 : 0;
  return (
    <div className="flex max-w-5xl flex-col gap-5">
      <PageHeader title={t("import.title")} subtitle={t("import.subtitle")} />
      <Stepper steps={[t("import.s1"), t("import.s2"), t("import.s3"), t("import.s4")]} current={step} />
      {step === 0 && <UploadStep onUploaded={setUpload} />}
      {step === 1 && upload && <MappingStep upload={upload} onPreview={(mapping, preview) => setChecked({ mapping, preview })} />}
      {step === 2 && upload && checked && (
        <>
          <div>
            <Button variant="ghost" icon={<ArrowLeft className="size-4" aria-hidden />} onClick={() => setChecked(null)}>
              {t("import.changeMatching")}
            </Button>
          </div>
          <ConfirmStep upload={upload} mapping={checked.mapping} initial={checked.preview} onConfirmed={() => setConfirmed(true)} />
        </>
      )}
      {step === 3 && upload && <DoneStep id={upload.id} />}
    </div>
  );
}
