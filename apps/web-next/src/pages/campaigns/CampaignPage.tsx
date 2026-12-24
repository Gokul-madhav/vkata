import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Pause, Play, Square } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { atLeast } from "../../api/auth";
import {
  campaignAction,
  deleteCampaign,
  duplicateCampaign,
  getCampaign,
  preflight,
  scheduleCampaign,
  startCampaign,
  type Campaign,
  type LiveCall,
} from "../../api/campaigns";
import { errorLines, newRequestId } from "../../api/client";
import { getReference } from "../../api/compliance";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  ButtonLink,
  Card,
  ConfirmDialog,
  DetailList,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  StatTile,
  StatusPill,
} from "../../components/kit";
import { clockTime, dateTime, num } from "../../lib/format";
import { callStatusTone, useValueLabel } from "../../lib/labels";
import { useCampaignLive } from "../../lib/useCampaignLive";
import { WEEKDAY_KEYS } from "./CampaignsPage";
import { CampaignResults } from "./CampaignResults";
import { CampaignStatusPill, ProgressBar } from "./parts";

const LIVE = ["scheduled", "running", "stopping"];

function Readiness({ c }: { c: Campaign }) {
  const { t } = useTranslation();
  const check = useQuery({ queryKey: ["campaign-preflight", c.id, c.updated_at], queryFn: () => preflight(c.id) });
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  const message = (code: string) => reference.data?.reasons[code] ?? code;
  if (check.isPending) return <LoadingBlock rows={3} />;
  if (check.isError) return <ErrorState error={check.error} onRetry={() => void check.refetch()} />;
  const p = check.data;
  // Outside calling hours: these people wait and are called later, they are not skipped.
  const waits = [...p.campaign_reasons.map((r) => r.code), ...Object.keys(p.blocked)].some((code) => p.temporary.includes(code));
  const blocked = Object.entries(p.blocked).filter(([code]) => !p.temporary.includes(code)).sort((a, b) => b[1] - a[1]);
  return (
    <Card title={t("campaign.beforeStart")}>
      <div className="flex flex-col gap-3">
        {p.ready ? (
          <Notice
            tone="ok"
            title={t("campaign.ready")}
            lines={[
              t("campaign.callable", { now: p.callable_now, total: p.audience_total }) +
                (p.audience_checked < p.audience_total ? ` ${t("campaign.checkedFirst", { count: p.audience_checked })}` : "") +
                ` ${t("campaign.hoursLine", { start: clockTime(p.window.start), end: clockTime(p.window.end) })}`,
            ]}
          />
        ) : (
          <Notice tone="bad" title={t("campaign.cannotStart")} lines={p.campaign_reasons.filter((r) => !p.temporary.includes(r.code)).map((r) => r.message)} />
        )}
        {waits && <Notice tone="warn" lines={[t("campaign.outsideHours", { start: clockTime(p.window.start) })]} />}
        {blocked.length > 0 && (
          <div>
            <p className="text-sm font-medium">{t("campaign.skipped")}</p>
            <ul className="mt-1 text-sm">
              {blocked.map(([code, n]) => (
                <li key={code} className="flex justify-between gap-3 border-b border-line py-1.5 last:border-0">
                  <span>{message(code)}</span>
                  <span className="font-medium tabular-nums">{n}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}

function Launch({ c }: { c: Campaign }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  // One key per launch intent: a double click or network retry can't launch twice.
  const key = useRef(newRequestId());
  const [when, setWhen] = useState("");
  const [asking, setAsking] = useState<"now" | "later" | null>(null);
  const [past, setPast] = useState(false);
  // The same facts as the check above, read again when asked.
  const facts = useQuery({ queryKey: ["campaign-preflight", c.id, c.updated_at], queryFn: () => preflight(c.id) });
  const done = (data: { campaign: Campaign }) => {
    setAsking(null);
    qc.setQueryData(["campaign", c.id], data.campaign);
    void qc.invalidateQueries({ queryKey: ["campaigns"] });
  };
  const start = useMutation({ mutationFn: () => startCampaign(c.id, key.current), onSuccess: done });
  const schedule = useMutation({ mutationFn: () => scheduleCampaign(c.id, new Date(when).toISOString(), key.current), onSuccess: done });
  const error = start.error ?? schedule.error;
  const busy = start.isPending || schedule.isPending;
  const ask = (what: "now" | "later") => {
    const over = what === "later" && new Date(when).getTime() < Date.now();
    setPast(over);
    if (over) return;
    start.reset();
    schedule.reset();
    void facts.refetch();
    setAsking(what);
  };
  const p = facts.data;
  return (
    <Card title={t("campaign.launch")}>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-end gap-3">
          <Button disabled={busy} onClick={() => ask("now")} icon={<Play className="size-4" aria-hidden />}>
            {t("campaign.startNow")}
          </Button>
          <span className="pb-2 text-sm text-muted">{t("campaign.or")}</span>
          <div className="w-56">
            <Field label={t("campaign.startAt")}>{(p) => <Input {...p} type="datetime-local" value={when} min={localMinute(new Date())} onChange={(e) => { setWhen(e.target.value); setPast(false); }} />}</Field>
          </div>
          <Button variant="secondary" disabled={busy || !when} onClick={() => ask("later")}>
            {t("campaign.schedule")}
          </Button>
        </div>
        <p className="text-xs text-muted">{t("campaign.launchNote")}</p>
        <Notice tone="bad" lines={past ? [t("campaign.startPast")] : []} />
      </div>
      <ConfirmDialog
        open={asking !== null}
        onClose={() => setAsking(null)}
        onConfirm={() => (asking === "later" ? schedule : start).mutate()}
        busy={busy}
        error={error}
        title={p ? t(asking === "later" ? "campaign.ask.titleLater" : "campaign.ask.title", { count: p.will_call }) : t("campaign.launch")}
        confirmLabel={t(asking === "later" ? "campaign.schedule" : "campaign.startNow")}
      >
        {!p ? (
          <LoadingBlock rows={2} />
        ) : (
          <div className="flex flex-col gap-2">
            {asking === "later" && <p>{t("campaign.ask.when", { at: dateTime(new Date(when).toISOString()) })}</p>}
            {p.credits_usual !== null && <p>{t("campaign.ask.usual", { n: num(p.credits_usual, 1) })}</p>}
            <p>{t("campaign.ask.max", { n: num(p.credits_max, 1), left: num(p.credits_left, 1) })}</p>
            {p.credits_max > p.credits_left && <p>{t("campaign.ask.runOut")}</p>}
            {p.called_last_day > 0 && <Notice tone="warn" lines={[t("campaign.ask.recent", { count: p.called_last_day })]} />}
          </div>
        )}
      </ConfirmDialog>
    </Card>
  );
}

/** "2026-12-24T18:05": what a date-and-time field compares with. */
function localMinute(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function Controls({ c }: { c: Campaign }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState<"stop" | "delete" | null>(null);
  const act = useMutation({
    mutationFn: (a: "pause" | "resume" | "stop") => campaignAction(c.id, a),
    onSuccess: (updated) => {
      setConfirm(null);
      qc.setQueryData(["campaign", c.id], updated);
      void qc.invalidateQueries({ queryKey: ["campaigns"] });
    },
  });
  const dup = useMutation({
    mutationFn: () => duplicateCampaign(c.id),
    onSuccess: (copy) => {
      void qc.invalidateQueries({ queryKey: ["campaigns"] });
      void navigate(`/campaigns/${copy.id}`);
    },
  });
  const del = useMutation({
    mutationFn: () => deleteCampaign(c.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["campaigns"] });
      void navigate("/campaigns");
    },
  });
  const error = act.error ?? dup.error ?? del.error;
  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap justify-end gap-2">
        {c.status === "draft" && (
          <ButtonLink to={`/campaigns/${c.id}/edit`} variant="secondary">
            {t("common.edit")}
          </ButtonLink>
        )}
        {(c.status === "running" || c.status === "scheduled") && (
          <Button variant="secondary" icon={<Pause className="size-4" aria-hidden />} onClick={() => act.mutate("pause")} disabled={act.isPending}>
            {t("campaign.pause")}
          </Button>
        )}
        {c.status === "paused" && (
          <Button icon={<Play className="size-4" aria-hidden />} onClick={() => act.mutate("resume")} disabled={act.isPending}>
            {t("campaign.resume")}
          </Button>
        )}
        {["running", "paused", "scheduled"].includes(c.status) && (
          <Button variant="secondary" icon={<Square className="size-4" aria-hidden />} onClick={() => setConfirm("stop")}>
            {t("campaign.stop")}
          </Button>
        )}
        <Button variant="secondary" icon={<Copy className="size-4" aria-hidden />} onClick={() => dup.mutate()} disabled={dup.isPending}>
          {t("campaign.duplicate")}
        </Button>
        {["draft", "stopped", "completed"].includes(c.status) && (
          <Button variant="ghost" onClick={() => setConfirm("delete")} disabled={del.isPending}>
            {t("common.delete")}
          </Button>
        )}
      </div>
      <Notice tone="bad" lines={error ? errorLines(error) : []} />
      <ConfirmDialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        onConfirm={() => (confirm === "stop" ? act.mutate("stop") : del.mutate())}
        busy={act.isPending || del.isPending}
        error={confirm === "stop" ? act.error : del.error}
        title={confirm === "stop" ? t("campaign.stopTitle") : t("campaign.deleteTitle")}
        confirmLabel={confirm === "stop" ? t("campaign.stopForGood") : t("common.delete")}
        danger
      >
        {confirm === "stop" ? t("campaign.stopBody") : t("campaign.deleteBody")}
      </ConfirmDialog>
    </div>
  );
}

function Results({ c }: { c: Campaign }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const p = c.progress;
  const outcomes = Object.entries(p.outcomes);
  return (
    <Card title={t("campaigns.progress")}>
      <div className="flex flex-col gap-5">
        <ProgressBar progress={p} />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <StatTile label={t("campaign.waiting")} value={p.queued} />
          <StatTile label={t("campaign.inProgress")} value={p.active} />
          <StatTile label={t("campaign.finished")} value={p.done} />
          <StatTile label={t("campaign.skippedCompliance")} value={p.blocked} />
          <StatTile label={t("campaign.cancelled")} value={p.cancelled} />
        </div>
        {(c.waiting ?? []).length > 0 && (
          <div>
            <p className="text-sm font-medium">{t("campaign.whyWaiting")}</p>
            <ul className="mt-1 space-y-0.5 text-sm text-muted">
              {c.waiting?.map((w) => (
                <li key={w.why}>
                  {t("campaign.waitingPeople", { count: w.people })} {t(`campaign.waitingWhy.${w.why}`)}
                  {w.at && ` ${t("campaign.waitingFrom", { at: dateTime(w.at) })}`}
                </li>
              ))}
            </ul>
          </div>
        )}
        {outcomes.length > 0 && (
          <div>
            <p className="text-sm font-medium">{t("campaign.callsMade")}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {outcomes.map(([k, v]) => (
                <span key={k} className="rounded-full border border-line px-3 py-1 text-sm">
                  {label(k)}: <strong className="font-semibold tabular-nums">{v}</strong>
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}

function LiveList({ title, calls, empty }: { title: string; calls: LiveCall[]; empty: string }) {
  const label = useValueLabel();
  return (
    <div>
      <h3 className="text-sm font-medium">{title}</h3>
      {calls.length === 0 ? (
        <p className="mt-1 text-sm text-muted">{empty}</p>
      ) : (
        <ul className="mt-1 flex flex-col gap-1.5 text-sm">
          {calls.map((x) => (
            <li key={x.id} className="flex items-center gap-2">
              <Link to={`/calls/${x.id}`} className="tabular-nums hover:underline">
                {x.to_masked}
              </Link>
              <StatusPill tone={callStatusTone(x.status)}>{label(x.status)}</StatusPill>
              {x.duration_s !== null && <span className="text-xs text-muted tabular-nums">{x.duration_s}s</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Counts and calls in flight, pushed over a WebSocket as calls change. */
function LivePanel({ c }: { c: Campaign }) {
  const { t } = useTranslation();
  const { snapshot: s, state } = useCampaignLive(c.id, true);
  return (
    <Card
      title={t("campaign.live")}
      action={<StatusPill tone={state === "live" ? "hot" : state === "closed" ? "neutral" : "warn"}>{t(`campaign.liveState.${state}`)}</StatusPill>}
    >
      {!s ? (
        <p className="text-sm text-muted" role="status">
          {t("campaign.waitingFirst")}
        </p>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <StatTile label={t("values.queued")} value={s.counts.queued} />
            <StatTile label={t("values.ringing")} value={s.counts.ringing} />
            <StatTile label={t("values.in_progress")} value={s.counts.in_progress} />
            <StatTile label={t("values.completed")} value={s.counts.completed} />
            <StatTile label={t("campaign.notConnected")} value={s.counts.not_connected} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <LiveList title={t("campaign.onPhone")} calls={s.live_calls} empty={t("campaign.noLive")} />
            <LiveList title={t("campaign.justFinished")} calls={s.recent_calls} empty={t("campaign.noRecent")} />
          </div>
        </div>
      )}
    </Card>
  );
}

function Settings({ c }: { c: Campaign }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  return (
    <Card title={t("campaign.settings")}>
      <DetailList
        layout="rows"
        items={[
          { label: t("campaignForm.callType"), value: t(`contacts.purpose.${c.call_category}`) },
          { label: t("filters.agent"), value: `${c.agent_name}${c.agent_version_no ? ` v${c.agent_version_no}` : ""}` },
          { label: t("campaignForm.number"), value: c.phone_number ?? "—" },
          { label: t("campaignForm.audience"), value: c.audience.all ? t("campaignForm.allContacts") : t("campaign.tagged", { tags: c.audience.tags.join(", ") }) },
          {
            label: t("campaign.hours"),
            value: `${clockTime(c.window_start)} – ${clockTime(c.window_end)} ${c.timezone}, ${c.weekdays.map((d) => t(`weekdays.${WEEKDAY_KEYS[d] ?? "mon"}`)).join(" ")}`,
          },
          { label: t("campaignForm.max_concurrent"), value: c.max_concurrent },
          {
            label: t("campaignForm.max_attempts"),
            value:
              c.max_attempts > 1
                ? t("campaign.attemptsLine", { n: c.max_attempts, min: c.retry_interval_min, on: c.retry_on.map((r) => label(r).toLowerCase()).join(", ") || "—" })
                : String(c.max_attempts),
          },
          { label: t("campaign.scheduledFor"), value: dateTime(c.start_at) },
          { label: t("campaign.launched"), value: dateTime(c.launched_at) },
        ]}
      />
    </Card>
  );
}

export function CampaignPage() {
  const { t } = useTranslation();
  const { campaignId = "" } = useParams();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const campaign = useQuery({
    queryKey: ["campaign", campaignId],
    queryFn: () => getCampaign(campaignId),
    refetchInterval: (q) => (q.state.data && LIVE.includes(q.state.data.status) ? 3000 : false),
  });
  if (campaign.isPending) return <LoadingBlock rows={6} />;
  if (campaign.isError) return <ErrorState page error={campaign.error} onRetry={() => void campaign.refetch()} />;
  const c = campaign.data;
  return (
    <>
      <PageHeader
        title={c.name}
        subtitle={[t(`contacts.purpose.${c.call_category}`), `${c.agent_name}${c.agent_version_no ? ` v${c.agent_version_no}` : ""}`, c.description]
          .filter(Boolean)
          .join(" · ")}
        actions={canEdit && <Controls c={c} />}
      />
      <div className="mb-4">
        <CampaignStatusPill status={c.status} />
      </div>
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          {c.status === "draft" && canEdit && (
            <>
              <Readiness c={c} />
              <Launch c={c} />
            </>
          )}
          {c.status !== "draft" && c.progress.total > 0 && <CampaignResults c={c} live={LIVE.includes(c.status)} />}
          {c.status !== "draft" && <Results c={c} />}
          {LIVE.includes(c.status) && <LivePanel c={c} />}
          {c.status === "draft" && !canEdit && (
            <Card>
              <p className="text-sm text-muted">{t("campaign.draftOnly")}</p>
            </Card>
          )}
        </div>
        <Settings c={c} />
      </div>
    </>
  );
}
