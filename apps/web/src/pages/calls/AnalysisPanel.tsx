import { dateTime } from "../../lib/format";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  FIELD_LABELS,
  FIELD_OPTIONS,
  correctAnalysis,
  getAnalysis,
  rerunAnalysis,
  type AnalysisField,
  type CallAnalysis,
  type Evidence,
} from "../../api/analysis";
import { humanize } from "../../api/calls";
import { errorLines } from "../../api/client";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";

const SOURCE_TEXT: Record<string, string> = {
  llm: "AI estimate",
  telephony: "From the phone network (not an estimate)",
  rules: "Decided by rule (the person did not speak)",
};

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  return typeof value === "string" ? humanize(value) : String(value);
}

function Quotes({ evidence, onJump }: { evidence: Evidence[]; onJump: (seq: number) => void }) {
  if (evidence.length === 0) return null;
  return (
    <ul className="mt-1 flex flex-col gap-1">
      {evidence.map((e, i) => (
        <li key={i} className="text-xs text-muted">
          <button type="button" className="text-left hover:underline" onClick={() => onJump(e.seq)}>
            “{e.quote}” <span className="tabular-nums">(line {e.seq})</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function CorrectForm({
  field,
  callId,
  onDone,
}: {
  field: AnalysisField;
  callId: string;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const options = FIELD_OPTIONS[field.name];
  const [value, setValue] = useState<string>(field.value === null || field.value === undefined ? "" : String(field.value));
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () =>
      correctAnalysis(callId, {
        field: field.name,
        value: field.name === "satisfaction_score" ? Number(value) : value,
        note,
      }),
    onSuccess: (data) => {
      qc.setQueryData(["calls", "analysis", callId], data);
      onDone();
    },
  });
  const label = `Correct ${FIELD_LABELS[field.name] ?? field.name}`;
  return (
    <form
      className="mt-2 flex flex-col gap-2 rounded-lg border border-line p-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {options ? (
        <SelectField label={label} value={value} onChange={(e) => setValue(e.target.value)}>
          {options.map((o) => (
            <option key={o} value={o}>
              {humanize(o)}
            </option>
          ))}
        </SelectField>
      ) : field.name === "summary" ? (
        <TextAreaField label={label} value={value} onChange={(e) => setValue(e.target.value)} />
      ) : (
        <TextField label={label} type="number" min={0} max={100} value={value} onChange={(e) => setValue(e.target.value)} />
      )}
      <TextField label="Why (optional)" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      {save.isError && <ErrorAlert lines={errorLines(save.error)} />}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          Save correction
        </Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function FieldRow({
  field,
  callId,
  canCorrect,
  onJump,
}: {
  field: AnalysisField;
  callId: string;
  canCorrect: boolean;
  onJump: (seq: number) => void;
}) {
  const [editing, setEditing] = useState(false);
  return (
    <div className="border-b border-line py-3 last:border-0">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="w-40 shrink-0 text-sm text-muted">{FIELD_LABELS[field.name] ?? field.name}</span>
        <span className={`font-medium ${field.name === "summary" ? "basis-full text-sm font-normal" : ""}`}>
          {field.name === "summary" ? (field.value as string) || "—" : show(field.value)}
        </span>
        {field.corrected && <Badge tone="ok">Corrected by a person</Badge>}
        {field.confidence !== null && (
          <span className="text-xs text-muted tabular-nums">confidence {Math.round(field.confidence * 100)}%</span>
        )}
        {canCorrect && !editing && (
          <button type="button" className="ml-auto text-xs text-accent hover:underline" onClick={() => setEditing(true)}>
            Correct
          </button>
        )}
      </div>
      {field.corrected && (
        <p className="mt-1 text-xs text-muted">
          AI said: {field.name === "summary" ? String(field.ai_value ?? "—") : show(field.ai_value)}
        </p>
      )}
      <Quotes evidence={field.evidence} onJump={onJump} />
      {editing && <CorrectForm field={field} callId={callId} onDone={() => setEditing(false)} />}
    </div>
  );
}

function List({ title, items }: { title: string; items?: string[] }) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <h3 className="text-sm font-medium">{title}</h3>
      <ul className="mt-1 list-disc pl-5 text-sm">
        {items.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ul>
    </div>
  );
}

/** Phase 7: what the analysis model concluded about a call, with the evidence it quoted and
 *  any human corrections. Every AI value is labelled as an estimate. */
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
  const jump = (seq: number) => {
    const el = document.getElementById(`seg-${seq}`);
    el?.scrollIntoView({ behavior: "smooth", block: "center" });
    el?.classList.add("ring-2", "ring-accent");
    window.setTimeout(() => el?.classList.remove("ring-2", "ring-accent"), 2000);
  };

  if (q.isPending) return <p className="text-sm text-muted">Loading the analysis…</p>;
  if (q.isError) return <ErrorAlert lines={errorLines(q.error)} />;
  const a = q.data;

  const rerunButton = canRerun && ended && (
    <Button onClick={() => rerun.mutate()} disabled={rerun.isPending || a.status === "pending"}>
      {a.status === "not_analysed" ? "Analyse now" : "Analyse again"}
    </Button>
  );

  if (!ended) return <p className="text-sm text-muted">The call is analysed after it ends.</p>;
  if (a.status === "not_analysed" || a.status === "pending") {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-muted">
          {a.status === "pending" ? "Analysing this call…" : "Waiting to be analysed (usually within a minute of the call ending)."}
        </p>
        {rerunButton}
      </div>
    );
  }
  if (a.status === "failed") {
    return (
      <div className="flex flex-col gap-3">
        <ErrorAlert title="The analysis failed" lines={[a.error ?? "Unknown error"]} />
        <div>{rerunButton}</div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <Badge tone={a.source === "llm" ? "warn" : "neutral"}>{SOURCE_TEXT[a.source ?? "llm"]}</Badge>
        {a.model && <span>model {a.model}</span>}
        {a.prompt_version && <span>· prompt {a.prompt_version}</span>}
        {a.dropped_evidence > 0 && (
          <span title="Quotes the model gave that are not in the transcript were removed.">
            · {a.dropped_evidence} unverifiable quote{a.dropped_evidence === 1 ? "" : "s"} removed
          </span>
        )}
        <span className="ml-auto">{rerunButton}</span>
      </div>
      {rerun.isError && <ErrorAlert lines={errorLines(rerun.error)} />}

      <div>
        {a.fields
          .filter((f) => a.source === "llm" || ["outcome", "summary"].includes(f.name))
          .map((f) => (
            <FieldRow key={f.name} field={f} callId={callId} canCorrect={canCorrect} onJump={jump} />
          ))}
      </div>

      {a.objections.length > 0 && (
        <div>
          <h3 className="text-sm font-medium">Objections</h3>
          <ul className="mt-1 flex flex-col gap-2 text-sm">
            {a.objections.map((o, i) => (
              <li key={i}>
                <Badge tone="neutral">{humanize(o.type)}</Badge> {o.detail}
                <Quotes evidence={o.evidence} onJump={jump} />
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <List title="What they want" items={a.summary.customer_requirements} />
        <List title="Key points" items={a.summary.key_points} />
        <List title="Next steps" items={a.summary.next_steps} />
      </div>
      {a.corrections.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted">Correction history ({a.corrections.length})</summary>
          <ol className="mt-2 flex flex-col gap-1 text-xs">
            {a.corrections.map((c) => (
              <li key={c.id}>
                {dateTime(c.created_at)} · {FIELD_LABELS[c.field] ?? c.field}: {show(c.ai_value)} →{" "}
                {show(c.corrected_value)}
                {c.note && <span className="text-muted"> · {c.note}</span>}
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
