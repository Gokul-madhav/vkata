import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { atLeast } from "../../api/auth";
import { formatDateTime, humanize } from "../../api/calls";
import { errorLines } from "../../api/client";
import {
  listAssignees,
  listFollowUps,
  scheduleCallback,
  updateFollowUp,
  type FollowUpItem,
  type FollowUpQuery,
} from "../../api/followups";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { areaClass, controlClass } from "../../components/ui/Field";

const KIND_LABELS: Record<string, string> = {
  callback: "Call back",
  send_information: "Send information",
  book_slot: "Book a visit / meeting",
  human_callback: "Person to call back",
};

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

function Row({ t, canEdit, canSchedule }: { t: FollowUpItem; canEdit: boolean; canSchedule: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState(t.notes);
  const [cbAt, setCbAt] = useState(toLocalInput(t.callback_at));
  const assignees = useQuery({ queryKey: ["followup-assignees"], queryFn: listAssignees, enabled: open && canEdit });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["followups"] });
  const save = useMutation({
    mutationFn: (body: Parameters<typeof updateFollowUp>[1]) => updateFollowUp(t.id, body),
    onSuccess: refresh,
  });
  const callback = useMutation({
    mutationFn: () => scheduleCallback(t.id, fromLocalInput(cbAt) ?? ""),
    onSuccess: refresh,
  });
  const overdue = t.status === "open" && t.due_at !== null && new Date(t.due_at) < new Date();
  return (
    <li className={`border-b border-line last:border-0 ${open ? "bg-surface-2/40" : ""}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-2 font-medium">
            {KIND_LABELS[t.kind] ?? humanize(t.kind)}
            {t.priority === "high" && <Badge tone="bad">High priority</Badge>}
            {t.status !== "open" && <Badge tone={t.status === "done" ? "ok" : "neutral"}>{humanize(t.status)}</Badge>}
            {overdue && <Badge tone="warn">Overdue</Badge>}
          </p>
          <p className="mt-0.5 truncate text-sm text-muted">
            {t.contact_name ?? t.to_masked ?? "Unknown contact"}
            {t.campaign_name && ` · ${t.campaign_name}`}
            {t.requested_time && ` · asked for "${t.requested_time}"`}
          </p>
        </div>
        <div className="text-right text-xs text-muted tabular-nums">
          <p>{t.assignee_name ? `Assigned to ${t.assignee_name}` : "Unassigned"}</p>
          <p>{t.due_at ? `Due ${formatDateTime(t.due_at)}` : "No due date"}</p>
          {t.callback_at && (
            <p>
              Callback {formatDateTime(t.callback_at)} {t.callback_status && `(${humanize(t.callback_status)})`}
            </p>
          )}
        </div>
        <Button size="sm" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? "Close" : "Open"}
        </Button>
      </div>
      {open && (
        <div className="flex flex-col gap-4 border-t border-dashed border-line px-5 py-4 text-sm">
          {t.details && <p className="whitespace-pre-line">{t.details}</p>}
          {t.call_id && (
            <Link to={`/calls/${t.call_id}`} className="text-accent hover:underline">
              Open the call →
            </Link>
          )}
          {canEdit && (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-xs font-medium text-muted">
                Assigned to
                <select
                  className={`${controlClass} text-ink`}
                  value={t.assigned_to ?? ""}
                  onChange={(e) => save.mutate({ assigned_to: e.target.value || null })}
                >
                  <option value="">Nobody</option>
                  {(assignees.data ?? []).map((a) => (
                    <option key={a.user_id} value={a.user_id}>
                      {a.name}
                    </option>
                  ))}
                  {t.assigned_to && !assignees.data?.some((a) => a.user_id === t.assigned_to) && (
                    <option value={t.assigned_to}>{t.assignee_name ?? "Current"}</option>
                  )}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium text-muted">
                Priority
                <select
                  className={`${controlClass} text-ink`}
                  value={t.priority}
                  onChange={(e) => save.mutate({ priority: e.target.value as FollowUpItem["priority"] })}
                >
                  {["low", "normal", "high"].map((p) => (
                    <option key={p} value={p}>
                      {humanize(p)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium text-muted">
                Due
                <input
                  type="datetime-local"
                  className={`${controlClass} text-ink`}
                  defaultValue={toLocalInput(t.due_at)}
                  onBlur={(e) => save.mutate({ due_at: fromLocalInput(e.target.value) })}
                />
              </label>
              {t.status === "open" ? (
                <>
                  <Button variant="primary" onClick={() => save.mutate({ status: "done" })}>
                    Mark done
                  </Button>
                  <Button onClick={() => save.mutate({ status: "cancelled" })}>Cancel task</Button>
                </>
              ) : (
                <Button onClick={() => save.mutate({ status: "open" })}>Reopen</Button>
              )}
            </div>
          )}
          {canEdit && (
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Notes
              <textarea
                className={`${areaClass} text-ink`}
                rows={2}
                maxLength={4000}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                onBlur={() => notes !== t.notes && save.mutate({ notes })}
              />
            </label>
          )}
          {canSchedule && t.status === "open" && (
            <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-surface p-3">
              <label className="flex flex-col gap-1 text-xs font-medium text-muted">
                Schedule a callback
                <input type="datetime-local" className={`${controlClass} text-ink`} value={cbAt} onChange={(e) => setCbAt(e.target.value)} />
              </label>
              <Button onClick={() => callback.mutate()} disabled={!cbAt || callback.isPending}>
                {t.callback_at ? "Move callback" : "Schedule callback"}
              </Button>
              <p className="basis-full text-xs text-muted">
                The call goes through the campaign again: consent, do-not-call, suppression and the calling window are checked when it is
                dialled. Outside calling hours it waits for the window to open; a paused campaign waits until resumed.
              </p>
            </div>
          )}
          <ErrorAlert lines={save.isError ? errorLines(save.error) : callback.isError ? errorLines(callback.error) : []} />
        </div>
      )}
    </li>
  );
}

const CHIPS: { label: string; q: FollowUpQuery }[] = [
  { label: "Open", q: { status: "open" } },
  { label: "Overdue", q: { status: "open", due: "overdue" } },
  { label: "Due today", q: { status: "open", due: "today" } },
  { label: "Mine", q: { status: "open", assigned: "me" } },
  { label: "Unassigned", q: { status: "open", assigned: "none" } },
  { label: "Done", q: { status: "done" } },
  { label: "All", q: { status: "all" } },
];

export function FollowUpsPage() {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "agent") : false;
  const canSchedule = org ? atLeast(org.role, "manager") : false;
  const [chip, setChip] = useState(0);
  const [page, setPage] = useState(1);
  const query = { ...(CHIPS[chip]?.q ?? {}), page };
  const list = useQuery({
    queryKey: ["followups", query],
    queryFn: () => listFollowUps(query),
    placeholderData: keepPreviousData,
  });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  return (
    <section aria-labelledby="fu-title" className="flex flex-col gap-6">
      <PageHeader
        id="fu-title"
        title="Follow-ups"
        description="Work that came out of calls: callbacks, information to send, visits to book. Created by the voice agent during the call and by the follow-up rules after the analysis."
      />
      <Panel flush>
      <div className="flex flex-wrap gap-1 border-b border-line px-4 py-3" role="radiogroup" aria-label="Show">
        {CHIPS.map((c, i) => (
          <button
            key={c.label}
            type="button"
            role="radio"
            aria-checked={chip === i}
            onClick={() => {
              setChip(i);
              setPage(1);
            }}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              chip === i ? "bg-accent/10 text-accent" : "text-muted hover:bg-surface-2 hover:text-ink"
            }`}
          >
            {c.label}
          </button>
        ))}
      </div>
        {list.isPending ? (
          <div className="flex flex-col gap-2 p-5">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : list.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(list.error)} />
          </div>
        ) : list.data.items.length === 0 ? (
          <EmptyState icon="inbox" title="Nothing here">
            Follow-ups appear when a caller asks for a callback, information or a visit.
          </EmptyState>
        ) : (
          <ul>
            {list.data.items.map((t) => (
              <Row key={t.id} t={t} canEdit={canEdit} canSchedule={canSchedule} />
            ))}
          </ul>
        )}
      {list.data && list.data.total > list.data.page_size && (
        <nav className="flex items-center justify-between border-t border-line px-5 py-3 text-sm" aria-label="Pages">
          <span className="text-muted">
            {list.data.total} follow-ups · page {page} of {pages}
          </span>
          <div className="flex gap-2">
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        </nav>
      )}
      </Panel>
    </section>
  );
}
