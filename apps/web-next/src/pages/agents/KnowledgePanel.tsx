import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { useTranslation } from "react-i18next";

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
import {
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  StatusPill,
  Textarea,
  cn,
  type Tone,
} from "../../components/kit";
import { dateTime } from "../../lib/format";

const TONE: Record<DocStatus, Tone> = { uploaded: "neutral", processing: "warn", ready: "ok", failed: "bad" };
const ACCEPT = ".pdf,.docx,.txt,.md";
const MAX_MB = 10;

function size(bytes: number | null) {
  if (bytes == null) return "";
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function Uploader({ agentId }: { agentId: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const problems: string[] = [];
      for (const file of files) {
        if (file.size > MAX_MB * 1024 * 1024) {
          problems.push(t("knowledge.tooBig", { name: file.name, mb: MAX_MB }));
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
      await qc.invalidateQueries({ queryKey: ["knowledge", agentId] });
    },
  });
  const pick = (list: FileList | null) => {
    if (list?.length) upload.mutate(Array.from(list));
  };
  return (
    <div className="flex flex-col gap-2">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e: DragEvent) => {
          e.preventDefault();
          setOver(false);
          pick(e.dataTransfer.files);
        }}
        className={cn(
          "flex flex-col items-center gap-2 rounded-card border-2 border-dashed px-4 py-6 text-center",
          over ? "border-accent bg-accent-soft" : "border-line bg-surface-2/40",
        )}
      >
        <p className="text-sm font-medium">{t("knowledge.drop")}</p>
        <p className="text-xs text-muted">{t("knowledge.dropHint", { mb: MAX_MB })}</p>
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          multiple
          className="sr-only"
          aria-label={t("knowledge.choose")}
          onChange={(e) => {
            pick(e.target.files);
            e.target.value = "";
          }}
        />
        <Button variant="secondary" icon={<Upload className="size-4" aria-hidden />} onClick={() => input.current?.click()} disabled={upload.isPending}>
          {upload.isPending ? t("knowledge.uploading") : t("knowledge.choose")}
        </Button>
      </div>
      <Notice tone="bad" title={errors.length ? t("knowledge.someFailed") : undefined} lines={errors} />
    </div>
  );
}

function FaqForm({ agentId }: { agentId: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const add = useMutation({
    mutationFn: () => createFaq(agentId, question.trim(), answer.trim()),
    onSuccess: async () => {
      setQuestion("");
      setAnswer("");
      await qc.invalidateQueries({ queryKey: ["knowledge", agentId] });
    },
  });
  return (
    <form
      className="flex flex-col gap-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <Field label={t("knowledge.question")}>
        {(p) => <Input {...p} value={question} maxLength={500} placeholder={t("knowledge.questionExample")} onChange={(e) => setQuestion(e.target.value)} />}
      </Field>
      <Field label={t("knowledge.answer")}>
        {(p) => <Textarea {...p} value={answer} maxLength={4000} onChange={(e) => setAnswer(e.target.value)} />}
      </Field>
      <Notice tone="bad" lines={add.isError ? errorLines(add.error) : []} />
      <div className="flex justify-end">
        <Button type="submit" disabled={question.trim().length < 3 || !answer.trim() || add.isPending}>
          {add.isPending ? t("knowledge.adding") : t("knowledge.addFaq")}
        </Button>
      </div>
    </form>
  );
}

function DocRow({ doc, canEdit }: { doc: KnowledgeDoc; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["knowledge", doc.agent_id] });
  const reprocess = useMutation({ mutationFn: () => reprocessKnowledge(doc.agent_id, doc.id), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => deleteKnowledge(doc.agent_id, doc.id), onSuccess: refresh });
  return (
    <li className="flex flex-col gap-1.5 px-5 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded bg-surface-2 px-1.5 py-0.5 text-xs font-medium text-muted">
          {doc.kind === "faq" ? "FAQ" : (doc.filename?.split(".").pop() ?? "file").toUpperCase()}
        </span>
        <span className="min-w-0 flex-1 truncate text-sm font-medium" title={doc.title}>
          {doc.title}
        </span>
        <StatusPill tone={TONE[doc.status]}>{t(`knowledge.status.${doc.status}`)}</StatusPill>
      </div>
      <p className="text-xs text-muted">
        {[size(doc.size_bytes), doc.status === "ready" ? t("knowledge.chunks", { count: doc.chunk_count }) : "", dateTime(doc.created_at)]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {doc.kind === "faq" && doc.faq_answer && <p className="line-clamp-2 text-xs">{doc.faq_answer}</p>}
      {doc.error && <p className="text-xs text-bad">{doc.error}</p>}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          {(doc.status === "failed" || doc.status === "uploaded") && (
            <Button size="sm" variant="secondary" disabled={reprocess.isPending} onClick={() => reprocess.mutate()}>
              {t("knowledge.retry")}
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={() => setConfirm(true)} aria-label={t("knowledge.deleteDoc", { title: doc.title })}>
            {t("common.delete")}
          </Button>
        </div>
      )}
      <Notice tone="bad" lines={reprocess.isError || remove.isError ? errorLines(reprocess.error ?? remove.error) : []} />
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        onConfirm={() => remove.mutate()}
        title={t("knowledge.deleteTitle")}
        confirmLabel={t("common.delete")}
        danger
      >
        {t("knowledge.deleteBody", { title: doc.title })}
      </ConfirmDialog>
    </li>
  );
}

function TrySearch({ agentId }: { agentId: string }) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const search = useMutation({ mutationFn: () => searchKnowledge(agentId, query.trim()) });
  return (
    <div className="flex flex-col gap-3">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (query.trim()) search.mutate();
        }}
      >
        <Input aria-label={t("knowledge.search")} placeholder={t("knowledge.searchHint")} value={query} maxLength={1000} onChange={(e) => setQuery(e.target.value)} />
        <Button type="submit" variant="secondary" disabled={!query.trim() || search.isPending}>
          {t("common.search")}
        </Button>
      </form>
      <Notice tone="bad" lines={search.isError ? errorLines(search.error) : []} />
      {search.data && (
        <ol className="flex flex-col gap-2">
          {search.data.items.length === 0 && <li className="text-sm text-muted">{t("knowledge.nothing")}</li>}
          {search.data.items.map((hit) => (
            <li key={hit.chunk_id} className="rounded-control bg-surface-2 px-3 py-2 text-sm">
              <p className="mb-1 text-xs text-muted">{t("knowledge.hit", { doc: hit.document_title, part: hit.seq + 1, score: hit.score.toFixed(2) })}</p>
              <p className="line-clamp-4 whitespace-pre-line">{hit.content}</p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

/** An agent's knowledge: documents and FAQs it looks up during calls. */
export function KnowledgePanel({ agentId, canEdit }: { agentId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const docs = useQuery({
    queryKey: ["knowledge", agentId],
    queryFn: () => listKnowledge(agentId),
    refetchInterval: (q) => (q.state.data?.items.some((d) => d.status === "uploaded" || d.status === "processing") ? 2000 : false),
  });
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
      <Card title={t("knowledge.docs")} bodyClassName="p-0">
        {docs.isPending ? (
          <div className="p-5">
            <LoadingBlock rows={2} />
          </div>
        ) : docs.isError ? (
          <div className="p-5">
            <ErrorState error={docs.error} onRetry={() => void docs.refetch()} />
          </div>
        ) : docs.data.items.length === 0 ? (
          <div className="p-5">
            <EmptyState title={t("knowledge.emptyTitle")} body={t("knowledge.emptyBody")} />
          </div>
        ) : (
          <ul className="divide-y divide-line">
            {docs.data.items.map((d) => (
              <DocRow key={d.id} doc={d} canEdit={canEdit} />
            ))}
          </ul>
        )}
      </Card>
      {canEdit && (
        <div className="flex flex-col gap-5">
          <Card title={t("knowledge.upload")}>
            <Uploader agentId={agentId} />
          </Card>
          <Card title={t("knowledge.addFaq")}>
            <FaqForm agentId={agentId} />
          </Card>
          <Card title={t("knowledge.trySearch")}>
            <TrySearch agentId={agentId} />
          </Card>
        </div>
      )}
    </div>
  );
}
