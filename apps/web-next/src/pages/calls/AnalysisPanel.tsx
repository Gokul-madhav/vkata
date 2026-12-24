import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  FIELD_OPTIONS,
  correctAnalysis,
  getAnalysis,
  rerunAnalysis,
  type AnalysisField,
  type CallAnalysis,
  type Evidence,
} from "../../api/analysis";
import { useAuth } from "../../auth/AuthProvider";
import { errorLines } from "../../api/client";
import { Badge, Button, ErrorState, Field, Input, LoadingBlock, Notice, Select, StatusPill, Textarea, jumpToSegment } from "../../components/kit";
import { dateTime } from "../../lib/format";
import { intentTone, useValueLabel } from "../../lib/labels";
import { outcomeTone, sentimentTone } from "../../lib/status";

function Quotes({ evidence }: { evidence: Evidence[] }) {
  const { t } = useTranslation();
  if (evidence.length === 0) return null;
  return (
    <ul className="mt-1 flex flex-col gap-1">
      {evidence.map((e, i) => (
        <li key={i} className="text-xs text-muted">
          <button type="button" className="text-left hover:underline" onClick={() => jumpToSegment(e.seq)}>
            “{e.quote}” <span className="tabular-nums">({t("analysis.line", { seq: e.seq })})</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function CorrectForm({ field, callId, onDone }: { field: AnalysisField; callId: string; onDone: () => void }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const qc = useQueryClient();
  const options = FIELD_OPTIONS[field.name];
  const [value, setValue] = useState(field.value === null || field.value === undefined ? "" : String(field.value));
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () =>
      correctAnalysis(callId, { field: field.name, value: field.name === "satisfaction_score" ? Number(value) : value, note }),
    onSuccess: (data) => {
      qc.setQueryData(["calls", "analysis", callId], data);
      onDone();
    },
  });
  const title = t("analysis.correctField", { field: t(`analysis.fields.${field.name}`, { defaultValue: field.name }) });
  return (
    <form
      className="mt-2 flex flex-col gap-3 rounded-card border border-line p-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label={title}>
        {(p) =>
          options ? (
            <Select {...p} value={value} onChange={(e) => setValue(e.target.value)}>
              {options.map((o) => (
                <option key={o} value={o}>
                  {label(o)}
                </option>
              ))}
            </Select>
          ) : field.name === "summary" ? (
            <Textarea {...p} value={value} onChange={(e) => setValue(e.target.value)} />
          ) : (
            <Input {...p} type="number" min={0} max={100} value={value} onChange={(e) => setValue(e.target.value)} />
          )
        }
      </Field>
      <Field label={t("analysis.why")}>{(p) => <Input {...p} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}</Field>
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>
          {t("analysis.saveCorrection")}
        </Button>
        <Button variant="secondary" onClick={onDone}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

function FieldValue({ field }: { field: AnalysisField }) {
  const label = useValueLabel();
  const v = field.value;
  if (v === null || v === undefined || v === "") return <span className="text-muted">—</span>;
  if (field.name === "summary") return <>{String(v)}</>;
  if (typeof v !== "string") return <>{String(v)}</>;
  const tone =
    field.name === "outcome" ? outcomeTone(v) : field.name === "sentiment" ? sentimentTone(v) : field.name === "buying_intent" ? intentTone(v) : null;
  return tone ? <StatusPill tone={tone}>{label(v)}</StatusPill> : <>{label(v)}</>;
}

function FieldRow({ field, callId, canCorrect }: { field: AnalysisField; callId: string; canCorrect: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const [editing, setEditing] = useState(false);
  const summary = field.name === "summary";
  return (
    <div className="border-b border-line py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="w-40 shrink-0 text-sm text-muted">{t(`analysis.fields.${field.name}`, { defaultValue: field.name })}</span>
        <span className={summary ? "basis-full text-sm" : "font-medium"}>
          <FieldValue field={field} />
        </span>
        {field.corrected && <StatusPill tone="ok">{t("analysis.corrected")}</StatusPill>}
        {field.confidence !== null && (
          <span className="text-xs text-muted tabular-nums">{t("analysis.confidence", { pct: Math.round(field.confidence * 100) })}</span>
        )}
        {canCorrect && !editing && (
          <button type="button" className="-my-2 ml-auto inline-flex min-h-10 items-center px-2 text-xs font-medium text-accent hover:underline" onClick={() => setEditing(true)}>
            {t("analysis.correct")}
          </button>
        )}
      </div>
      {field.corrected && (
        <p className="mt-1 text-xs text-muted">
          {t("analysis.aiSaid", {
            value: summary ? String(field.ai_value ?? "—") : typeof field.ai_value === "string" ? label(field.ai_value) : String(field.ai_value ?? "—"),
          })}
        </p>
      )}
      <Quotes evidence={field.evidence} />
      {editing && <CorrectForm field={field} callId={callId} onDone={() => setEditing(false)} />}
    </div>
  );
}

function Bullets({ title, items }: { title: string; items?: string[] }) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul className="mt-1 list-disc pl-5 text-sm">
        {items.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ul>
    </div>
  );
}

/** What the analysis model concluded, with the quotes it relied on and human corrections.
 * Every AI value is labelled as an estimate. */
export function AnalysisPanel({
  callId,
  ended,
  canCorrect,
  canRerun,
}: {
  callId: string;
  ended: boolean;
  canCorrect: boolean;
  canRerun: boolean;
}) {
  const { t } = useTranslation();
  const { me } = useAuth();
  const label = useValueLabel();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["calls", "analysis", callId],
    queryFn: () => getAnalysis(callId),
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return ended && (s === "pending" || s === "not_analysed") ? 4000 : false;
    },
  });
  const rerun = useMutation({
    mutationFn: () => rerunAnalysis(callId),
    onSuccess: (data: CallAnalysis) => qc.setQueryData(["calls", "analysis", callId], data),
  });

  if (!ended) return <p className="text-sm text-muted">{t("analysis.afterEnd")}</p>;
  if (q.isPending) return <LoadingBlock rows={2} />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const a = q.data;
  const rerunButton = canRerun && (
    <Button variant="secondary" size="sm" onClick={() => rerun.mutate()} disabled={rerun.isPending || a.status === "pending"}>
      {a.status === "not_analysed" ? t("analysis.analyseNow") : t("analysis.analyseAgain")}
    </Button>
  );

  if (a.status === "not_analysed" || a.status === "pending") {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-muted">{a.status === "pending" ? t("analysis.pending") : t("analysis.waiting")}</p>
        {rerunButton}
      </div>
    );
  }
  if (a.status === "failed") {
    return (
      <div className="flex flex-col gap-3">
        <Notice tone="bad" title={t("analysis.failed")} lines={[a.error ?? t("analysis.unknownError")]} />
        <div>{rerunButton}</div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <StatusPill tone={a.source === "llm" ? "warn" : "neutral"}>{t(`analysis.source.${a.source ?? "llm"}`)}</StatusPill>
        {me?.platform_admin && a.model && <span>{t("analysis.model", { model: a.model })}</span>}
        {me?.platform_admin && a.prompt_version && <span>· {t("analysis.prompt", { version: a.prompt_version })}</span>}
        {a.dropped_evidence > 0 && <span>· {t("analysis.dropped", { count: a.dropped_evidence })}</span>}
        <span className="ml-auto">{rerunButton}</span>
      </div>
      <Notice tone="bad" lines={rerun.isError ? errorLines(rerun.error) : []} />
      <div>
        {a.fields
          .filter((f) => a.source === "llm" || ["outcome", "summary"].includes(f.name))
          .map((f) => (
            <FieldRow key={f.name} field={f} callId={callId} canCorrect={canCorrect} />
          ))}
      </div>
      {a.objections.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold">{t("analysis.objections")}</h3>
          <ul className="mt-1 flex flex-col gap-2 text-sm">
            {a.objections.map((o, i) => (
              <li key={i}>
                <Badge>{label(o.type)}</Badge> {o.detail}
                <Quotes evidence={o.evidence} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <Bullets title={t("analysis.wants")} items={a.summary.customer_requirements} />
        <Bullets title={t("analysis.keyPoints")} items={a.summary.key_points} />
        <Bullets title={t("analysis.nextSteps")} items={a.summary.next_steps} />
      </div>
      {a.corrections.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted">{t("analysis.history", { count: a.corrections.length })}</summary>
          <ol className="mt-2 flex flex-col gap-1 text-xs">
            {a.corrections.map((c) => (
              <li key={c.id}>
                {dateTime(c.created_at)} · {t(`analysis.fields.${c.field}`, { defaultValue: c.field })}:{" "}
                {typeof c.ai_value === "string" ? label(c.ai_value) : String(c.ai_value ?? "—")} →{" "}
                {typeof c.corrected_value === "string" ? label(c.corrected_value) : String(c.corrected_value ?? "—")}
                {c.note && <span className="text-muted"> · {c.note}</span>}
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
