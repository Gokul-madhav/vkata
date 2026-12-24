import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { listAssignees, listFollowUps, scheduleCallback, updateFollowUp, type FollowUpItem, type FollowUpQuery } from "../../api/followups";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Field,
  Input,
  Kanban,
  LoadingBlock,
  Notice,
  PageHeader,
  SegmentedControl,
  Select,
  StatusPill,
  Textarea,
  cn,
} from "../../components/kit";
import { dateTime } from "../../lib/format";
import { useValueLabel } from "../../lib/labels";
import { PhoneLink } from "./AddFollowUp";

/** <input type="datetime-local"> value (local time) <-> ISO with offset. */
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function fromLocalInput(v: string): string | null {
  return v ? new Date(v).toISOString() : null;
}

function useSave(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Parameters<typeof updateFollowUp>[1]) => updateFollowUp(id, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["followups"] }),
  });
}

function Pills({ f }: { f: FollowUpItem }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const overdue = f.status === "open" && f.due_at !== null && new Date(f.due_at) < new Date();
  return (
    <>
      {f.priority === "high" && <StatusPill tone="hot">{t("followups.high")}</StatusPill>}
      {f.status !== "open" && <StatusPill tone={f.status === "done" ? "ok" : "neutral"}>{label(f.status)}</StatusPill>}
      {overdue && <StatusPill tone="warn">{t("followups.overdue")}</StatusPill>}
    </>
  );
}

function Who({ f }: { f: FollowUpItem }) {
  const { t } = useTranslation();
  return (
    <>
      {f.contact_name ?? (f.phone ? null : (f.to_masked ?? t("followups.unknown")))}
      {f.phone && (
        <>
          {f.contact_name && " · "}
          <PhoneLink phone={f.phone} />
        </>
      )}
      {f.campaign_name && ` · ${f.campaign_name}`}
      {f.requested_time && ` · ${t("followups.askedFor", { time: f.requested_time })}`}
    </>
  );
}

function Editor({ f, canEdit, canSchedule }: { f: FollowUpItem; canEdit: boolean; canSchedule: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const qc = useQueryClient();
  const [notes, setNotes] = useState(f.notes);
  const [cbAt, setCbAt] = useState(toLocalInput(f.callback_at));
  const assignees = useQuery({ queryKey: ["followup-assignees"], queryFn: listAssignees, enabled: canEdit });
  const save = useSave(f.id);
  const callback = useMutation({
    mutationFn: () => scheduleCallback(f.id, fromLocalInput(cbAt) ?? ""),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["followups"] }),
  });
  return (
    <div className="flex flex-col gap-4 border-t border-dashed border-line px-5 py-4 text-sm">
      {f.call_id && (
        <Link to={`/calls/${f.call_id}`} className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
          {t("followups.openCall")}
          <ArrowUpRight className="size-4" aria-hidden />
        </Link>
      )}
      {canEdit && (
        <div className="flex flex-wrap items-end gap-3">
          <Field label={t("followups.assignedTo")}>
            {(p) => (
              <Select {...p} value={f.assigned_to ?? ""} onChange={(e) => save.mutate({ assigned_to: e.target.value || null })}>
                <option value="">{t("followups.nobody")}</option>
                {(assignees.data ?? []).map((a) => (
                  <option key={a.user_id} value={a.user_id}>
                    {a.name}
                  </option>
                ))}
                {f.assigned_to && !assignees.data?.some((a) => a.user_id === f.assigned_to) && (
                  <option value={f.assigned_to}>{f.assignee_name ?? f.assigned_to}</option>
                )}
              </Select>
            )}
          </Field>
          <Field label={t("followups.priority")}>
            {(p) => (
              <Select {...p} value={f.priority} onChange={(e) => save.mutate({ priority: e.target.value as FollowUpItem["priority"] })}>
                {(["low", "normal", "high"] as const).map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t("followups.due")}>
            {(p) => <Input {...p} type="datetime-local" defaultValue={toLocalInput(f.due_at)} onBlur={(e) => save.mutate({ due_at: fromLocalInput(e.target.value) })} />}
          </Field>
          {f.status === "open" ? (
            <>
              <Button onClick={() => save.mutate({ status: "done" })}>{t("followups.markDone")}</Button>
              <Button variant="secondary" onClick={() => save.mutate({ status: "cancelled" })}>
                {t("followups.cancelTask")}
              </Button>
            </>
          ) : (
            <Button variant="secondary" onClick={() => save.mutate({ status: "open" })}>
              {t("followups.reopen")}
            </Button>
          )}
        </div>
      )}
      {canEdit && (
        <Field label={t("followups.notes")}>
          {(p) => (
            <Textarea {...p} rows={2} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== f.notes && save.mutate({ notes })} />
          )}
        </Field>
      )}
      {canSchedule && f.status === "open" && (
        <div className="flex flex-wrap items-end gap-3 rounded-card border border-line bg-surface p-3">
          <Field label={t("followups.scheduleCallback")}>{(p) => <Input {...p} type="datetime-local" value={cbAt} onChange={(e) => setCbAt(e.target.value)} />}</Field>
          <Button variant="secondary" onClick={() => callback.mutate()} disabled={!cbAt || callback.isPending}>
            {f.callback_at ? t("followups.moveCallback") : t("followups.scheduleButton")}
          </Button>
          <p className="basis-full text-xs text-muted">{t("followups.callbackNote")}</p>
        </div>
      )}
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : callback.isError ? errorLines(callback.error) : []} />
    </div>
  );
}

function Row({ f, canEdit, canSchedule }: { f: FollowUpItem; canEdit: boolean; canSchedule: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const [open, setOpen] = useState(false);
  return (
    <li className={cn("border-b border-line last:border-0", open && "bg-surface-2/40")}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-2 font-medium">
            {t(`followups.kinds.${f.kind}`, { defaultValue: label(f.kind) })}
            <Pills f={f} />
          </p>
          <p className="mt-0.5 text-sm text-muted">
            <Who f={f} />
          </p>
          {f.details && <p className={cn("mt-1 text-sm whitespace-pre-line", !open && "sm:line-clamp-2")}>{f.details}</p>}
        </div>
        <div className="text-xs text-muted tabular-nums max-sm:basis-full sm:text-right">
          <p>{f.assignee_name ? t("followups.assignedName", { name: f.assignee_name }) : t("followups.unassigned")}</p>
          <p>{f.due_at ? t("followups.dueAt", { at: dateTime(f.due_at) }) : t("followups.noDue")}</p>
          {f.callback_at && (
            <p>
              {t("followups.callbackAt", { at: dateTime(f.callback_at) })} {f.callback_status && `(${label(f.callback_status)})`}
            </p>
          )}
        </div>
        <Button size="sm" variant="secondary" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? t("common.close") : t("followups.open")}
        </Button>
      </div>
      {open && <Editor f={f} canEdit={canEdit} canSchedule={canSchedule} />}
    </li>
  );
}

function BoardCard({ f, canEdit }: { f: FollowUpItem; canEdit: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const save = useSave(f.id);
  return (
    <article className="flex flex-col gap-2 rounded-card border border-line bg-surface p-3 text-sm shadow-card">
      <p className="flex flex-wrap items-center gap-1.5 font-medium">
        {t(`followups.kinds.${f.kind}`, { defaultValue: label(f.kind) })}
        <Pills f={f} />
      </p>
      <p className="text-xs text-muted">
        <Who f={f} />
      </p>
      {f.details && <p className="line-clamp-4 whitespace-pre-line">{f.details}</p>}
      {f.due_at && <p className="text-xs text-muted tabular-nums">{t("followups.dueAt", { at: dateTime(f.due_at) })}</p>}
      <div className="flex flex-wrap gap-2">
        {f.call_id && (
          <Link to={`/calls/${f.call_id}`} className="text-xs font-medium text-accent hover:underline">
            {t("followups.openCall")}
          </Link>
        )}
        {canEdit &&
          (f.status === "open" ? (
            <Button size="sm" variant="secondary" className="ml-auto" disabled={save.isPending} onClick={() => save.mutate({ status: "done" })}>
              {t("followups.markDone")}
            </Button>
          ) : (
            <Button size="sm" variant="ghost" className="ml-auto" disabled={save.isPending} onClick={() => save.mutate({ status: "open" })}>
              {t("followups.reopen")}
            </Button>
          ))}
      </div>
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
    </article>
  );
}

function Board({ canEdit }: { canEdit: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const lists = useQueries({
    queries: (["open", "done", "cancelled"] as const).map((status) => ({
      queryKey: ["followups", { status, board: true }],
      queryFn: () => listFollowUps({ status }),
    })),
  });
  const failed = lists.find((l) => l.isError);
  if (lists.some((l) => l.isPending)) return <LoadingBlock rows={4} />;
  if (failed) return <ErrorState error={failed.error} onRetry={() => lists.forEach((l) => void l.refetch())} />;
  return (
    <>
      <Kanban
        label={t("followups.board")}
        columns={(["open", "done", "cancelled"] as const).map((status, i) => ({
          key: status,
          title: label(status),
          items: lists[i]?.data?.items ?? [],
        }))}
        cardKey={(f) => f.id}
        renderCard={(f) => <BoardCard f={f} canEdit={canEdit} />}
      />
      <p className="mt-3 text-xs text-muted">{t("followups.boardNote")}</p>
    </>
  );
}

const CHIPS: { key: string; q: FollowUpQuery }[] = [
  { key: "open", q: { status: "open" } },
  { key: "overdue", q: { status: "open", due: "overdue" } },
  { key: "today", q: { status: "open", due: "today" } },
  { key: "mine", q: { status: "open", assigned: "me" } },
  { key: "unassigned", q: { status: "open", assigned: "none" } },
  { key: "done", q: { status: "done" } },
  { key: "all", q: { status: "all" } },
];

function ListView({ canEdit, canSchedule }: { canEdit: boolean; canSchedule: boolean }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const chip = CHIPS.find((c) => c.key === params.get("show")) ?? CHIPS[0];
  const [page, setPage] = useState(1);
  const query = { ...(chip?.q ?? {}), page };
  const list = useQuery({ queryKey: ["followups", query], queryFn: () => listFollowUps(query), placeholderData: keepPreviousData });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  return (
    <Card bodyClassName="p-0">
      <div className="border-b border-line px-4 py-3">
        <SegmentedControl
          label={t("followups.show")}
          value={chip?.key ?? "open"}
          onChange={(v) => {
            setParams(
              (prev) => {
                const next = new URLSearchParams(prev);
                next.set("show", v);
                return next;
              },
              { replace: true },
            );
            setPage(1);
          }}
          options={CHIPS.map((c) => ({ value: c.key, label: t(`followups.chips.${c.key}`) }))}
        />
      </div>
      {list.isPending ? (
        <div className="p-5">
          <LoadingBlock rows={3} />
        </div>
      ) : list.isError ? (
        <div className="p-5">
          <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <div className="p-5">
          <EmptyState title={t("followups.emptyTitle")} body={t("followups.emptyBody")} />
        </div>
      ) : (
        <ul>
          {list.data.items.map((f) => (
            <Row key={f.id} f={f} canEdit={canEdit} canSchedule={canSchedule} />
          ))}
        </ul>
      )}
      {list.data && list.data.total > list.data.page_size && (
        <nav className="flex items-center justify-between border-t border-line px-5 py-3 text-sm" aria-label={t("table.pages")}>
          <span className="text-muted">{t("table.summary", { count: list.data.total, page, pages })}</span>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              {t("table.previous")}
            </Button>
            <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              {t("table.next")}
            </Button>
          </div>
        </nav>
      )}
    </Card>
  );
}

export function FollowUpsPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "agent") : false;
  const canSchedule = org ? atLeast(org.role, "manager") : false;
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "board" ? "board" : "list";
  return (
    <>
      <PageHeader
        title={t("followups.title")}
        subtitle={t("followups.subtitle")}
        actions={
          <SegmentedControl
            label={t("followups.view")}
            value={view}
            onChange={(v) => setParams(v === "board" ? { view: "board" } : {}, { replace: true })}
            options={[
              { value: "list", label: t("followups.list") },
              { value: "board", label: t("followups.board") },
            ]}
          />
        }
      />
      {view === "board" ? <Board canEdit={canEdit} /> : <ListView canEdit={canEdit} canSchedule={canSchedule} />}
    </>
  );
}
