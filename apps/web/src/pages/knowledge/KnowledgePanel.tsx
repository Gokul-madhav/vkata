import { dateTime } from "../../lib/format";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type DragEvent, type FormEvent } from "react";

import {
  createFaq,
  deleteKnowledge,
  listKnowledge,
  reprocessKnowledge,
  searchKnowledge,
  uploadKnowledge,
  type DocStatus,
  type KnowledgeDoc,
} from "../../api/agents";
import { errorLines } from "../../api/client";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { controlClass, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, Panel } from "../../components/ui/Page";

const STATUS: Record<DocStatus, { tone: "ok" | "bad" | "warn" | "neutral"; label: string }> = {
  uploaded: { tone: "neutral", label: "Queued" },
  processing: { tone: "warn", label: "Processing" },
  ready: { tone: "ok", label: "Ready" },
  failed: { tone: "bad", label: "Failed" },
};
const ACCEPT = ".pdf,.docx,.txt,.md";
const MAX_MB = 10;

function size(bytes: number | null) {
  if (bytes == null) return "";
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function Uploader({ agentId }: { agentId: string }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const problems: string[] = [];
      for (const file of files) {
        if (file.size > MAX_MB * 1024 * 1024) {
          problems.push(`${file.name}: larger than ${MAX_MB} MB`);
          continue;
        }
        try {
          await uploadKnowledge(agentId, file);
        } catch (e) {
          problems.push(`${file.name}: ${errorLines(e).join(" ")}`);
        }
      }
      return problems;
    },
    onSuccess: async (problems) => {
      setErrors(problems);
      await queryClient.invalidateQueries({ queryKey: ["knowledge", agentId] });
    },
  });
  const pick = (list: FileList | null) => {
    if (list?.length) upload.mutate(Array.from(list));
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    pick(e.dataTransfer.files);
  };

  return (
    <div className="flex flex-col gap-2">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        className={`flex flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-6 text-center ${
          over ? "border-accent bg-accent/5" : "border-line bg-surface-2/40"
        }`}
      >
        <p className="text-sm font-medium">Drop PDF, DOCX or TXT files here</p>
        <p className="text-xs text-muted">Up to {MAX_MB} MB each. Scanned PDFs (images only) can't be read yet.</p>
        <input ref={input} type="file" accept={ACCEPT} multiple className="sr-only" aria-label="Choose files to upload"
          onChange={(e) => {
            pick(e.target.files);
            e.target.value = "";
          }} />
        <Button onClick={() => input.current?.click()} disabled={upload.isPending}>
          {upload.isPending ? "Uploading…" : "Choose files"}
        </Button>
      </div>
      <ErrorAlert lines={errors} title="Some files were not added" />
    </div>
  );
}

function FaqForm({ agentId }: { agentId: string }) {
  const queryClient = useQueryClient();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const add = useMutation({
    mutationFn: () => createFaq(agentId, question.trim(), answer.trim()),
    onSuccess: async () => {
      setQuestion("");
      setAnswer("");
      await queryClient.invalidateQueries({ queryKey: ["knowledge", agentId] });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    add.mutate();
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
      <TextField label="Question" value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)}
        placeholder="e.g. Is there a swimming pool?" />
      <TextAreaField label="Answer" value={answer} maxLength={4000} onChange={(e) => setAnswer(e.target.value)} />
      {add.isError && <ErrorAlert lines={errorLines(add.error)} />}
      <div className="flex justify-end">
        <Button type="submit" variant="primary" disabled={question.trim().length < 3 || !answer.trim() || add.isPending}>
          {add.isPending ? "Adding…" : "Add FAQ"}
        </Button>
      </div>
    </form>
  );
}

function DocRow({ doc, canEdit }: { doc: KnowledgeDoc; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["knowledge", doc.agent_id] });
  const reprocess = useMutation({ mutationFn: () => reprocessKnowledge(doc.agent_id, doc.id), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => deleteKnowledge(doc.agent_id, doc.id), onSuccess: refresh });
  const status = STATUS[doc.status];
  return (
    <li className="flex flex-col gap-1.5 px-5 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded bg-surface-2 px-1.5 py-0.5 text-xs font-medium text-muted">
          {doc.kind === "faq" ? "FAQ" : (doc.filename?.split(".").pop() ?? "file").toUpperCase()}
        </span>
        <span className="min-w-0 flex-1 truncate text-sm font-medium" title={doc.title}>
          {doc.title}
        </span>
        <Badge tone={status.tone}>{status.label}</Badge>
      </div>
      <p className="text-xs text-muted">
        {[size(doc.size_bytes), doc.status === "ready" ? `${doc.chunk_count} chunks` : "", dateTime(doc.created_at)]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {doc.kind === "faq" && doc.faq_answer && <p className="line-clamp-2 text-xs">{doc.faq_answer}</p>}
      {doc.error && <p className="text-xs text-bad">{doc.error}</p>}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          {(doc.status === "failed" || doc.status === "uploaded") && (
            <Button size="sm" disabled={reprocess.isPending} onClick={() => reprocess.mutate()}>
              {reprocess.isPending ? "Retrying…" : "Retry processing"}
            </Button>
          )}
          {confirm ? (
            <>
              <Button variant="danger" size="sm" disabled={remove.isPending} onClick={() => remove.mutate()}>
                Delete for good
              </Button>
              <Button size="sm" onClick={() => setConfirm(false)}>
                Keep
              </Button>
            </>
          ) : (
            <Button size="sm" onClick={() => setConfirm(true)} aria-label={`Delete ${doc.title}`}>
              Delete
            </Button>
          )}
        </div>
      )}
      {(reprocess.isError || remove.isError) && <ErrorAlert lines={errorLines(reprocess.error ?? remove.error)} />}
    </li>
  );
}

function SearchBox({ agentId }: { agentId: string }) {
  const [query, setQuery] = useState("");
  const search = useMutation({ mutationFn: () => searchKnowledge(agentId, query.trim()) });
  return (
    <div className="flex flex-col gap-3">
      <form className="flex gap-2" onSubmit={(e) => {
        e.preventDefault();
        if (query.trim()) search.mutate();
      }}>
        <input aria-label="Search the knowledge base" className={controlClass}
          placeholder="Ask what a caller might ask…" value={query} maxLength={1000} onChange={(e) => setQuery(e.target.value)} />
        <Button type="submit" disabled={!query.trim() || search.isPending}>
          Search
        </Button>
      </form>
      {search.isError && <ErrorAlert lines={errorLines(search.error)} />}
      {search.data && (
        <ol className="flex flex-col gap-2">
          {search.data.items.length === 0 && <li className="text-sm text-muted">Nothing found.</li>}
          {search.data.items.map((hit) => (
            <li key={hit.chunk_id} className="rounded-lg bg-surface-2 px-3 py-2 text-sm">
              <p className="mb-1 text-xs text-muted">
                {hit.document_title} · part {hit.seq + 1} · match {hit.score.toFixed(2)}
              </p>
              <p className="line-clamp-4 whitespace-pre-line">{hit.content}</p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

export function KnowledgePanel({ agentId, canEdit }: { agentId: string; canEdit: boolean }) {
  const docs = useQuery({
    queryKey: ["knowledge", agentId],
    queryFn: () => listKnowledge(agentId),
    // Poll while anything is still being processed by the worker.
    refetchInterval: (q) =>
      q.state.data?.items.some((d) => d.status === "uploaded" || d.status === "processing") ? 2000 : false,
  });
  return (
    <div className="grid gap-5 lg:grid-cols-[3fr_2fr]">
      <Panel flush headingLevel={3} title="Documents and FAQs" icon="book" className="self-start">
        {docs.isPending ? (
          <div className="p-5">
            <Skeleton className="h-12" />
          </div>
        ) : docs.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(docs.error)} />
          </div>
        ) : docs.data.items.length === 0 ? (
          <EmptyState icon="book" title="Nothing yet">
            Add price lists, brochures or FAQs: the agent looks up the relevant parts during a call.
          </EmptyState>
        ) : (
          <ul className="divide-y divide-line">
            {docs.data.items.map((d) => (
              <DocRow key={d.id} doc={d} canEdit={canEdit} />
            ))}
          </ul>
        )}
      </Panel>
      <div className="flex flex-col gap-5">
        {canEdit && (
          <>
            <Panel headingLevel={3} title="Upload files">
              <Uploader agentId={agentId} />
            </Panel>
            <Panel headingLevel={3} title="Add an FAQ">
              <FaqForm agentId={agentId} />
            </Panel>
            <Panel headingLevel={3} title="Try a search">
              <SearchBox agentId={agentId} />
            </Panel>
          </>
        )}
      </div>
    </div>
  );
}
