import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { errorLines, saveBlob } from "../../api/client";
import {
  confirmImport,
  downloadImportErrors,
  getImport,
  IMPORT_TARGETS,
  previewImport,
  PURPOSE_LABELS,
  SOURCE_LABELS,
  uploadImport,
  type ColumnMapping,
  type ConsentSource,
  type ImportPreview,
  type Purpose,
  type UploadedImport,
} from "../../api/contacts";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { PageHeader } from "../../components/ui/Page";
import { SelectField, TextField } from "../../components/ui/Field";
import { fieldKey, splitTags } from "./tags";

const MAX_MB = 10;
const ACTION_TONES = { create: "ok", update: "ok", skip: "warn", error: "bad" } as const;
const ACTION_LABELS = { create: "New", update: "Update", skip: "Skip", error: "Error" } as const;

function Steps({ step }: { step: number }) {
  const names = ["Upload", "Match columns", "Check and import", "Done"];
  return (
    <ol className="flex flex-wrap items-center gap-x-2 gap-y-2 text-sm" aria-label="Import steps">
      {names.map((n, i) => (
        <li key={n} aria-current={i === step ? "step" : undefined} className="flex items-center gap-2">
          <span
            className={`grid size-6 place-items-center rounded-full text-xs font-semibold ${
              i < step ? "bg-ok text-white" : i === step ? "bg-accent text-accent-ink" : "bg-surface-2 text-muted"
            }`}
          >
            {i + 1}
          </span>
          <span className={i === step ? "font-medium" : "text-muted"}>{n}</span>
          {i < names.length - 1 && <span aria-hidden className="mx-1 h-px w-8 bg-line" />}
        </li>
      ))}
    </ol>
  );
}

function UploadStep({ onUploaded }: { onUploaded: (u: UploadedImport) => void }) {
  const [tooBig, setTooBig] = useState(false);
  const upload = useMutation({ mutationFn: uploadImport, onSuccess: onUploaded });
  return (
    <Card className="flex flex-col gap-4">
      <p className="text-sm text-muted">
        Upload a .csv or .xlsx file (up to {MAX_MB} MB, 50,000 rows). The first row must hold the column names. You will
        check every row before anything is saved.
      </p>
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        Contact file
        <input
          type="file"
          accept=".csv,.xlsx"
          aria-label="Contact file"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (!file) return;
            setTooBig(file.size > MAX_MB * 1024 * 1024);
            if (file.size <= MAX_MB * 1024 * 1024) upload.mutate(file);
          }}
        />
      </label>
      {upload.isPending && <p className="text-sm text-muted">Reading the file…</p>}
      {tooBig && <ErrorAlert lines={[`The file is larger than ${MAX_MB} MB. Split it and upload the parts.`]} />}
      {upload.isError && <ErrorAlert lines={errorLines(upload.error)} />}
    </Card>
  );
}

function MappingStep({
  upload,
  onPreview,
}: {
  upload: UploadedImport;
  onPreview: (mapping: ColumnMapping, preview: ImportPreview) => void;
}) {
  const [fields, setFields] = useState<ColumnMapping["fields"]>(upload.suggested_mapping?.fields ?? {});
  const [keepOthers, setKeepOthers] = useState(true);
  const used = new Set(Object.values(fields));
  const mapping: ColumnMapping = {
    fields,
    custom_fields: keepOthers
      ? Object.fromEntries(upload.columns.filter((c) => !used.has(c)).map((c) => [fieldKey(c), c]))
      : {},
  };
  const preview = useMutation({
    mutationFn: () => previewImport(upload.id, mapping, "skip"),
    onSuccess: (p) => onPreview(mapping, p),
  });
  return (
    <Card className="flex flex-col gap-5">
      <p className="text-sm">
        <span className="font-medium">{upload.filename}</span>: {upload.rows_total} rows, {upload.columns.length}{" "}
        columns. Match each field to a column.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        {IMPORT_TARGETS.map((t) => (
          <SelectField
            key={t.key}
            label={t.label}
            value={fields[t.key] ?? ""}
            onChange={(e) =>
              setFields((f) =>
                Object.fromEntries(
                  Object.entries({ ...f, [t.key]: e.target.value }).filter(([, col]) => col),
                ) as ColumnMapping["fields"],
              )
            }
          >
            <option value="">(not in this file)</option>
            {upload.columns.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </SelectField>
        ))}
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={keepOthers} onChange={(e) => setKeepOthers(e.target.checked)} />
        Keep the other columns as custom fields
        {keepOthers && Object.keys(mapping.custom_fields).length > 0 && (
          <span className="text-muted">({Object.keys(mapping.custom_fields).join(", ")})</span>
        )}
      </label>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <caption className="mb-1 text-left text-muted">First rows of the file</caption>
          <thead>
            <tr>
              {upload.columns.map((c) => (
                <th key={c} className="border-b border-line px-2 py-1 text-left font-medium">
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
      {preview.isError && <ErrorAlert lines={errorLines(preview.error)} />}
      <div>
        <Button variant="primary" disabled={!fields.phone || preview.isPending} onClick={() => preview.mutate()}>
          {preview.isPending ? "Checking rows…" : "Check rows"}
        </Button>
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
  const [onDuplicate, setOnDuplicate] = useState<"skip" | "update">("skip");
  const [tags, setTags] = useState("");
  const [withConsent, setWithConsent] = useState(false);
  const [purpose, setPurpose] = useState<Purpose>("service");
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
        tags: splitTags(tags),
        consent: withConsent ? { purpose, source, evidence_ref: evidence, dlt_registered: dlt } : null,
      }),
    onSuccess: onConfirmed,
  });
  const counts = preview.data?.counts;
  const willImport = counts ? counts.create + counts.update : 0;
  return (
    <Card className="flex flex-col gap-5">
      {counts && (
        <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4" aria-label="Row summary">
          {(
            [
              ["New contacts", counts.create],
              ["Updates", counts.update],
              ["Skipped", counts.skip],
              ["Errors", counts.error],
            ] as const
          ).map(([k, v]) => (
            <div key={k} className="rounded-lg bg-surface-2 p-3">
              <dt className="text-xs text-muted">{k}</dt>
              <dd className="text-xl font-semibold">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {preview.data && preview.data.rows.some((r) => r.errors.length > 0) && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="mb-1 text-left text-xs text-muted">
              Rows that will not be imported as they are (first {preview.data.rows.length} shown; the full list is in the
              error report afterwards)
            </caption>
            <thead className="text-left text-xs text-muted">
              <tr>
                <th className="px-2 py-1 font-medium">Row</th>
                <th className="px-2 py-1 font-medium">Number</th>
                <th className="px-2 py-1 font-medium">Result</th>
                <th className="px-2 py-1 font-medium">Problem</th>
              </tr>
            </thead>
            <tbody>
              {preview.data.rows
                .filter((r) => r.errors.length > 0)
                .map((r) => (
                  <tr key={r.row} className="border-t border-line">
                    <td className="px-2 py-1.5">{r.row}</td>
                    <td className="px-2 py-1.5">{r.phone ?? "—"}</td>
                    <td className="px-2 py-1.5">
                      <Badge tone={ACTION_TONES[r.action]}>{ACTION_LABELS[r.action]}</Badge>
                    </td>
                    <td className="px-2 py-1.5">{r.errors.join("; ")}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label="Numbers that are already contacts"
          value={onDuplicate}
          onChange={(e) => setOnDuplicate(e.target.value as "skip" | "update")}
        >
          <option value="skip">Skip them</option>
          <option value="update">Update them with the file's values</option>
        </SelectField>
        <TextField
          label="Add tags to every imported contact"
          value={tags}
          onChange={(e) => setTags(e.target.value)}
          hint="Separate with commas, e.g. diwali-2026"
        />
      </div>
      <fieldset className="flex flex-col gap-3 rounded-lg border border-line p-4">
        <legend className="px-1 text-sm font-medium">Consent</legend>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={withConsent} onChange={(e) => setWithConsent(e.target.checked)} />
          Every person in this file gave consent, and we hold the evidence
        </label>
        {withConsent && (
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
              hint="Where the proof is kept, e.g. 'Website enquiry form export, Nov 2026'"
            />
            <label className="flex items-center gap-2 self-end pb-2 text-sm">
              <input type="checkbox" checked={dlt} onChange={(e) => setDlt(e.target.checked)} />
              Registered in the DLT consent register
            </label>
          </div>
        )}
        {!withConsent && (
          <p className="text-xs text-muted">
            Without consent the contacts are imported but cannot be called until consent is recorded.
          </p>
        )}
      </fieldset>
      {confirm.isError && <ErrorAlert lines={errorLines(confirm.error)} />}
      <div>
        <Button
          variant="primary"
          disabled={confirm.isPending || willImport === 0 || (withConsent && !evidence.trim())}
          onClick={() => confirm.mutate()}
        >
          Import {willImport} contact{willImport === 1 ? "" : "s"}
        </Button>
      </div>
    </Card>
  );
}

function DoneStep({ id }: { id: string }) {
  const imp = useQuery({
    queryKey: ["contact-import", id],
    queryFn: () => getImport(id),
    refetchInterval: (q) => (q.state.data && ["completed", "failed"].includes(q.state.data.status) ? false : 2000),
  });
  const download = useMutation({
    mutationFn: () => downloadImportErrors(id),
    onSuccess: (blob) => saveBlob(blob, "import-errors.csv"),
  });
  const d = imp.data;
  if (!d || d.status === "importing" || d.status === "uploaded") {
    return (
      <Card>
        <p className="text-sm" role="status">
          Importing… you can leave this page; the import continues in the background.
        </p>
      </Card>
    );
  }
  return (
    <Card className="flex flex-col gap-4">
      {d.status === "failed" ? (
        <ErrorAlert title="The import failed" lines={[d.error ?? "Unknown error"]} />
      ) : (
        <Alert tone="ok" title="Import finished">
          {d.rows_created} new, {d.rows_updated} updated, {d.rows_skipped} skipped, {d.rows_failed} with errors.
        </Alert>
      )}
      <div className="flex flex-wrap gap-2">
        {d.has_error_report && (
          <Button onClick={() => download.mutate()} disabled={download.isPending}>
            Download error report
          </Button>
        )}
        <Link to="/contacts" className="inline-flex items-center rounded-lg bg-accent px-3.5 py-2 text-sm font-medium text-accent-ink">
          Go to contacts
        </Link>
      </div>
      {download.isError && <ErrorAlert lines={errorLines(download.error)} />}
    </Card>
  );
}

export function ImportPage() {
  const [upload, setUpload] = useState<UploadedImport | null>(null);
  const [checked, setChecked] = useState<{ mapping: ColumnMapping; preview: ImportPreview } | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const step = confirmed ? 3 : checked ? 2 : upload ? 1 : 0;
  return (
    <section aria-labelledby="import-title" className="flex flex-col gap-6">
      <PageHeader
        id="import-title"
        back={{ to: "/contacts", label: "Contacts" }}
        title="Import contacts"
        description="Upload a CSV or Excel file, match its columns, check the preview, then import."
      />
      <Steps step={step} />
      {step === 0 && <UploadStep onUploaded={setUpload} />}
      {step === 1 && upload && (
        <MappingStep upload={upload} onPreview={(mapping, preview) => setChecked({ mapping, preview })} />
      )}
      {step === 2 && upload && checked && (
        <>
          <div>
            <Button onClick={() => setChecked(null)}>← Change column matching</Button>
          </div>
          <ConfirmStep
            upload={upload}
            mapping={checked.mapping}
            initial={checked.preview}
            onConfirmed={() => setConfirmed(true)}
          />
        </>
      )}
      {step === 3 && upload && <DoneStep id={upload.id} />}
    </section>
  );
}
