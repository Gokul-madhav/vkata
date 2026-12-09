import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { atLeast } from "../../api/auth";
import {
  campaignAction,
  deleteCampaign,
  duplicateCampaign,
  getCampaign,
  OUTCOME_LABELS,
  preflight,
  scheduleCampaign,
  startCampaign,
  WEEKDAYS,
  type Campaign,
  type LiveCall,
} from "../../api/campaigns";
import { errorLines, newRequestId } from "../../api/client";
import { getReference } from "../../api/compliance";
import { PURPOSE_LABELS } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Icon } from "../../components/ui/Icon";
import { Button, LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { DetailList, PageHeader, Panel } from "../../components/ui/Page";
import { TextField } from "../../components/ui/Field";
import { useCampaignLive } from "../../lib/useCampaignLive";
import { formatDateTime } from "../contacts/tags";
import { ProgressBar, StatusBadge } from "./parts";

const LIVE = ["scheduled", "running", "stopping"];

function Readiness({ c }: { c: Campaign }) {
  const check = useQuery({ queryKey: ["campaign-preflight", c.id, c.updated_at], queryFn: () => preflight(c.id) });
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  const message = (code: string) => reference.data?.reasons[code] ?? code;
  if (check.isPending) return <Skeleton className="h-24" />;
  if (check.isError) return <ErrorAlert lines={errorLines(check.error)} />;
  const p = check.data;
  const blocked = Object.entries(p.blocked).sort((a, b) => b[1] - a[1]);
  return (
    <Panel title="Before you start" icon="shield" bodyClassName="flex flex-col gap-3">
      {p.ready ? (
        <Alert tone="ok" title="Ready to start">
          {p.callable_now} of {p.audience_total} contacts can be called now
          {p.audience_checked < p.audience_total ? ` (checked the first ${p.audience_checked})` : ""}. Calling hours:{" "}
          {p.window.start}–{p.window.end}.
        </Alert>
      ) : (
        <ErrorAlert
          title="This campaign cannot start yet"
          lines={p.campaign_reasons.filter((r) => !p.temporary.includes(r.code)).map((r) => r.message)}
        />
      )}
      {p.campaign_reasons.some((r) => p.temporary.includes(r.code)) && (
        <Alert tone="warn">
          Outside calling hours right now. Calls wait until {p.window.start} on the next calling day.
        </Alert>
      )}
      {blocked.length > 0 && (
        <div>
          <p className="text-sm font-medium">Contacts that will be skipped</p>
          <ul className="mt-1 text-sm">
            {blocked.map(([code, n]) => (
              <li key={code} className="flex justify-between gap-3 border-b border-line py-1.5 last:border-0">
                <span>{message(code)}</span>
                <span className="font-medium">{n}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}

function Launch({ c }: { c: Campaign }) {
  const queryClient = useQueryClient();
  // One key per launch intent: a double click or network retry can't launch twice.
  const key = useRef(newRequestId());
  const [when, setWhen] = useState("");
  const done = (data: { campaign: Campaign }) => {
    queryClient.setQueryData(["campaign", c.id], data.campaign);
    void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
  };
  const start = useMutation({ mutationFn: () => startCampaign(c.id, key.current), onSuccess: done });
  const schedule = useMutation({
    mutationFn: () => scheduleCampaign(c.id, new Date(when).toISOString(), key.current),
    onSuccess: done,
  });
  const error = start.error ?? schedule.error;
  const busy = start.isPending || schedule.isPending;
  return (
    <Panel title="Launch" icon="play" bodyClassName="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <Button variant="primary" disabled={busy} onClick={() => start.mutate()}>
          <Icon name="play" className="size-3.5" />
          Start now
        </Button>
        <span className="pb-2 text-sm text-muted">or</span>
        <div className="w-56">
          <TextField label="Start at" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
        </div>
        <Button disabled={busy || !when} onClick={() => schedule.mutate()}>
          Schedule
        </Button>
      </div>
      <p className="text-xs text-muted">
        Starting fixes the contact list: contacts added later are not included. Everyone is re-checked before each call.
      </p>
      {error && <ErrorAlert lines={errorLines(error)} />}
    </Panel>
  );
}

function Controls({ c }: { c: Campaign }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [confirmStop, setConfirmStop] = useState(false);
  const act = useMutation({
    mutationFn: (a: "pause" | "resume" | "stop") => campaignAction(c.id, a),
    onSuccess: (updated) => {
      queryClient.setQueryData(["campaign", c.id], updated);
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      setConfirmStop(false);
    },
  });
  const dup = useMutation({
    mutationFn: () => duplicateCampaign(c.id),
    onSuccess: (copy) => {
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      void navigate(`/campaigns/${copy.id}`);
    },
  });
  const del = useMutation({
    mutationFn: () => deleteCampaign(c.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      void navigate("/campaigns");
    },
  });
  const error = act.error ?? dup.error ?? del.error;
  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap justify-end gap-2">
        {c.status === "draft" && <LinkButton to={`/campaigns/${c.id}/edit`}>Edit</LinkButton>}
        {(c.status === "running" || c.status === "scheduled") && (
          <Button onClick={() => act.mutate("pause")} disabled={act.isPending}>
            Pause
          </Button>
        )}
        {c.status === "paused" && (
          <Button variant="primary" onClick={() => act.mutate("resume")} disabled={act.isPending}>
            Resume
          </Button>
        )}
        {["running", "paused", "scheduled"].includes(c.status) &&
          (confirmStop ? (
            <>
              <Button variant="danger" onClick={() => act.mutate("stop")} disabled={act.isPending}>
                Yes, stop for good
              </Button>
              <Button onClick={() => setConfirmStop(false)}>Cancel</Button>
            </>
          ) : (
            <Button onClick={() => setConfirmStop(true)}>Stop</Button>
          ))}
        <Button onClick={() => dup.mutate()} disabled={dup.isPending}>
          Duplicate
        </Button>
        {["draft", "stopped", "completed"].includes(c.status) && (
          <Button variant="ghost" onClick={() => del.mutate()} disabled={del.isPending}>
            Delete
          </Button>
        )}
      </div>
      {confirmStop && (
        <p className="text-xs text-muted">
          Calls in progress finish; nobody else is called. A stopped campaign cannot be resumed.
        </p>
      )}
      {error && <ErrorAlert lines={errorLines(error)} />}
    </div>
  );
}

function Results({ c }: { c: Campaign }) {
  const p = c.progress;
  const stats: [string, number][] = [
    ["Waiting", p.queued],
    ["In progress", p.active],
    ["Finished", p.done],
    ["Skipped (compliance)", p.blocked],
    ["Cancelled", p.cancelled],
  ];
  const outcomes = Object.entries(p.outcomes);
  return (
    <Panel title="Progress" icon="chart" bodyClassName="flex flex-col gap-5">
      <ProgressBar progress={p} />
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {stats.map(([k, v]) => (
          <div key={k} className="rounded-lg border border-line bg-surface-2/50 px-3 py-2.5">
            <dt className="truncate text-xs text-muted">{k}</dt>
            <dd className="mt-0.5 text-xl font-semibold tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      {outcomes.length > 0 && (
        <div>
          <p className="text-sm font-medium">Call results</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {outcomes.map(([k, v]) => (
              <span key={k} className="rounded-full border border-line px-3 py-1 text-sm">
                {OUTCOME_LABELS[k] ?? k}: <strong className="font-semibold tabular-nums">{v}</strong>
              </span>
            ))}
          </div>
        </div>
      )}
    </Panel>
  );
}

const LIVE_LABEL: Record<string, string> = {
  connecting: "Connecting…",
  live: "Live",
  reconnecting: "Reconnecting…",
  closed: "Not live",
};

/** Phase 8: counts and calls in flight, pushed over a WebSocket as calls change. */
function LivePanel({ c }: { c: Campaign }) {
  const { snapshot, state } = useCampaignLive(c.id, true);
  const s = snapshot;
  const counts: [string, number][] = s
    ? [
        ["Queued", s.counts.queued],
        ["Ringing", s.counts.ringing],
        ["In progress", s.counts.in_progress],
        ["Completed", s.counts.completed],
        ["Not connected", s.counts.not_connected],
      ]
    : [];
  return (
    <Panel
      icon="activity"
      title={
        <>
          Live calls
          <Badge tone={state === "live" ? "ok" : state === "closed" ? "neutral" : "warn"}>{LIVE_LABEL[state]}</Badge>
        </>
      }
      bodyClassName="flex flex-col gap-4"
    >
      {!s ? (
        <p className="text-sm text-muted">Waiting for the first update…</p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {counts.map(([k, v]) => (
              <div key={k} className="rounded-lg border border-line bg-surface-2/50 px-3 py-2.5">
                <dt className="truncate text-xs text-muted">{k}</dt>
                <dd className="mt-0.5 text-xl font-semibold tabular-nums">{v}</dd>
              </div>
            ))}
          </dl>
          <div className="grid gap-4 md:grid-cols-2">
            <LiveList title="On the phone now" calls={s.live_calls} empty="No call in progress." />
            <LiveList title="Just finished" calls={s.recent_calls} empty="No finished calls yet." />
          </div>
        </>
      )}
    </Panel>
  );
}

function LiveList({ title, calls, empty }: { title: string; calls: LiveCall[]; empty: string }) {
  return (
    <div>
      <h3 className="text-sm font-medium">{title}</h3>
      {calls.length === 0 ? (
        <p className="mt-1 text-sm text-muted">{empty}</p>
      ) : (
        <ul className="mt-1 flex flex-col gap-1 text-sm">
          {calls.map((x) => (
            <li key={x.id} className="flex items-center gap-2">
              <Link to={`/calls/${x.id}`} className="tabular-nums hover:underline">
                {x.to_masked}
              </Link>
              <Badge tone={x.status === "completed" ? "ok" : LIVE_CALL_ACTIVE.includes(x.status) ? "warn" : "neutral"}>
                {x.status.replace(/_/g, " ")}
              </Badge>
              {x.duration_s !== null && <span className="text-xs text-muted tabular-nums">{x.duration_s}s</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const LIVE_CALL_ACTIVE = ["validating", "initiating", "ringing", "answered", "in_progress"];

function Settings({ c }: { c: Campaign }) {
  const rows: [string, string][] = [
    ["Call type", PURPOSE_LABELS[c.call_category]],
    ["Agent", `${c.agent_name}${c.agent_version_no ? ` v${c.agent_version_no}` : ""}`],
    ["Calling number", c.phone_number ?? "—"],
    ["Contacts", c.audience.all ? "All contacts" : `Tagged ${c.audience.tags.join(", ")}`],
    [
      "Hours",
      `${c.window_start.slice(0, 5)}–${c.window_end.slice(0, 5)} ${c.timezone}, ${c.weekdays.map((d) => WEEKDAYS[d]).join(" ")}`,
    ],
    ["Calls at once", String(c.max_concurrent)],
    [
      "Attempts",
      `${c.max_attempts}${c.max_attempts > 1 ? `, ${c.retry_interval_min} min apart, on ${c.retry_on.join(", ") || "—"}` : ""}`,
    ],
    ["Scheduled for", formatDateTime(c.start_at)],
    ["Launched", formatDateTime(c.launched_at)],
  ];
  return (
    <Panel title="Settings">
      <DetailList columns={1} items={rows.map(([label, value]) => ({ label, value }))} />
    </Panel>
  );
}

export function CampaignPage() {
  const { campaignId = "" } = useParams();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const campaign = useQuery({
    queryKey: ["campaign", campaignId],
    queryFn: () => getCampaign(campaignId),
    refetchInterval: (q) => (q.state.data && LIVE.includes(q.state.data.status) ? 3000 : false),
  });
  if (campaign.isPending) return <Skeleton className="h-40" />;
  if (campaign.isError) return <ErrorAlert lines={errorLines(campaign.error)} />;
  const c = campaign.data;
  return (
    <section aria-labelledby="campaign-title" className="flex flex-col gap-6">
      <PageHeader
        id="campaign-title"
        back={{ to: "/campaigns", label: "Campaigns" }}
        title={c.name}
        badges={<StatusBadge status={c.status} />}
        meta={`${PURPOSE_LABELS[c.call_category]} · ${c.agent_name}${c.agent_version_no ? ` v${c.agent_version_no}` : ""}`}
        description={c.description || undefined}
        actions={canEdit && <Controls c={c} />}
      />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          {c.status === "draft" && canEdit && (
            <>
              <Readiness c={c} />
              <Launch c={c} />
            </>
          )}
          {c.status !== "draft" && <Results c={c} />}
          {LIVE.includes(c.status) && <LivePanel c={c} />}
          {c.status === "draft" && !canEdit && (
            <Panel>
              <p className="text-sm text-muted">This campaign is a draft and has not started yet.</p>
            </Panel>
          )}
        </div>
        <Settings c={c} />
      </div>
    </section>
  );
}
