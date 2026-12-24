import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronRight, Headphones } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { atLeast } from "../../api/auth";
import {
  formatDuration,
  formatInr,
  getCall,
  getRecordingUrl,
  LIVE_STATUSES,
  type CallCost,
  type CallDetail as CallDetailData,
  type CostLine,
  type Recording,
} from "../../api/calls";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import {
  AudioPlayer,
  Badge,
  Button,
  Card,
  DetailList,
  ErrorState,
  LoadingBlock,
  Notice,
  StatTile,
  StatusPill,
  Timeline,
  TranscriptView,
  cn,
  type AudioHandle,
  type Tone,
} from "../../components/kit";
import { dateTime } from "../../lib/format";
import { formatDay, formatTime } from "../../lib/days";
import { callStatusTone, useValueLabel } from "../../lib/labels";
import { outcomeTone } from "../../lib/status";
import { AddFollowUp } from "../followups/AddFollowUp";
import { AnalysisPanel } from "./AnalysisPanel";
import { CallProblem } from "./CallProblem";

export function useCall(callId: string) {
  return useQuery({
    queryKey: ["calls", "detail", callId],
    queryFn: () => getCall(callId),
    enabled: Boolean(callId),
    refetchInterval: (q) => (q.state.data && LIVE_STATUSES.includes(q.state.data.status) ? 2000 : false),
  });
}

const BASIS_TONE: Record<CostLine["basis"], Tone> = { billed: "ok", estimate: "neutral", share: "neutral", unpriced: "warn" };

function CostBreakdown({ cost }: { cost: CallCost }) {
  const { t } = useTranslation();
  // Which vendors and models run the calls is for the platform admin only.
  const vendors = Boolean(useAuth().me?.platform_admin);
  return (
    <div className="flex flex-col gap-3">
      <table className="w-full text-sm">
        <caption className="sr-only">{t("call.costTitle")}</caption>
        <thead className="text-left text-xs text-muted">
          <tr>
            <th className="pb-2 font-medium">{t("call.costItem")}</th>
            {vendors && <th className="hidden pb-2 font-medium md:table-cell">{t("call.costHow")}</th>}
            <th className="pb-2 font-medium">{t("call.costType")}</th>
            <th className="pb-2 text-right font-medium">{t("call.costAmount")}</th>
          </tr>
        </thead>
        <tbody>
          {cost.lines.map((l) => (
            <tr key={l.key} className="border-t border-line align-top">
              <td className="py-2 pr-3 font-medium">
                {vendors ? l.label : t(`call.costLine.${l.key}`, { defaultValue: t("call.costItem") })}
                {vendors && <p className="text-xs font-normal text-muted md:hidden">{l.detail}</p>}
              </td>
              {vendors && <td className="hidden py-2 pr-3 text-muted md:table-cell">{l.detail}</td>}
              <td className="py-2 pr-3">
                <StatusPill tone={BASIS_TONE[l.basis]}>{t(`call.basis.${l.basis}`)}</StatusPill>
              </td>
              <td className="py-2 text-right tabular-nums">{formatInr(l.amount_inr, 4)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-line font-semibold">
            <td className="py-2">{t("call.costTotal")}</td>
            {vendors && <td className="hidden md:table-cell" />}
            <td />
            <td className="py-2 text-right tabular-nums">
              {formatInr(cost.total_inr)}
              <span className="block text-xs font-normal text-muted">≈ ${cost.total_usd}</span>
            </td>
          </tr>
        </tfoot>
      </table>
      <p className="text-xs text-muted">
        {cost.per_minute_inr && <>{t("call.perMinute", { amount: formatInr(cost.per_minute_inr) })} </>}
        {t("call.costNote", { rate: cost.usd_inr })}
      </p>
      <Notice tone="warn" title={cost.notes.length ? t("call.notCounted") : undefined} lines={vendors ? cost.notes : []} />
    </div>
  );
}

function RecordingRow({
  callId,
  rec,
  canListen,
  primary,
  onTime,
  handle,
}: {
  callId: string;
  rec: Recording;
  canListen: boolean;
  primary: boolean;
  onTime: (ms: number) => void;
  handle: React.Ref<AudioHandle>;
}) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const [url, setUrl] = useState<string | null>(null);
  const link = useMutation({ mutationFn: () => getRecordingUrl(callId, rec.id), onSuccess: (r) => setUrl(r.url) });
  return (
    <li className="flex flex-col gap-2 border-b border-line py-2 first:pt-0 last:border-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <StatusPill tone={rec.stored ? "ok" : rec.status === "failed" ? "bad" : rec.status === "deleted" ? "neutral" : "warn"}>{label(rec.status)}</StatusPill>
        <span className="tabular-nums">{formatDuration(rec.duration_s)}</span>
        {rec.size_bytes != null && <span className="text-muted">{Math.round(rec.size_bytes / 1024)} KB</span>}
        {rec.status === "deleted" && <span className="text-muted">{t("call.recordingExpired")}</span>}
        {rec.last_error && <span className="text-bad">{rec.last_error}</span>}
        {rec.stored && canListen && !url && (
          <Button size="sm" onClick={() => link.mutate()} disabled={link.isPending} icon={<Headphones className="size-4" aria-hidden />}>
            {link.isPending ? t("common.loading") : t("call.listen")}
          </Button>
        )}
      </div>
      {url && (
        <AudioPlayer
          src={url}
          downloadName={`call-${callId}.mp3`}
          onTime={primary ? onTime : undefined}
          handle={primary ? handle : undefined}
        />
      )}
      <Notice tone="bad" lines={link.isError ? errorLines(link.error) : []} />
    </li>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted">{children}</p>;
}

/** Everything about one call. `compact` = one column (the drawer); else two columns. */
export function CallDetailView({ callId, compact = false }: { callId: string; compact?: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const { org, me } = useAuth();
  const canListen = org ? atLeast(org.role, "manager") : false;
  const canCorrect = org ? atLeast(org.role, "agent") : false;
  const player = useRef<AudioHandle>(null);
  const [playMs, setPlayMs] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const call = useCall(callId);

  if (call.isPending) return <LoadingBlock rows={5} />;
  if (call.isError) return <ErrorState error={call.error} onRetry={() => void call.refetch()} />;
  const c: CallDetailData = call.data;
  const live = LIVE_STATUSES.includes(c.status);
  // Nobody talked: the problem above says it all, so no empty tiles, recording or transcript.
  const talked = Boolean(c.answered_at || c.duration_s || c.transcript.length || c.recordings.length);
  const firstStored = c.recordings.findIndex((r) => r.stored);

  const facts = [
    ...(c.direction === "inbound"
      ? [
          { label: t("call.caller"), value: c.to_masked || t("call.hiddenCaller") },
          { label: t("call.calledNumber"), value: c.from_e164 ?? "—" },
        ]
      : [
          { label: t("call.from"), value: c.from_e164 ?? "—" },
          { label: t("call.to"), value: c.to_masked || "—" },
        ]),
    {
      label: t("call.contact"),
      value: c.contact ? (
        <Link to={`/contacts/${c.contact.id}`} className="text-accent hover:underline">
          {c.contact.name}
        </Link>
      ) : (
        "—"
      ),
    },
    {
      label: t("call.campaign"),
      value: c.campaign ? (
        <Link to={`/campaigns/${c.campaign.id}`} className="text-accent hover:underline">
          {c.campaign.name}
        </Link>
      ) : (
        t("call.testCall")
      ),
    },
    {
      label: t("call.agent"),
      value: c.agent ? (
        <Link to={`/agents/${c.agent.id}`} className="text-accent hover:underline">{`${c.agent.name} v${c.agent.version_no}`}</Link>
      ) : (
        "—"
      ),
    },
    { label: t(c.status === "queued" ? "call.due" : "call.queued"), value: dateTime(c.called_at) },
    { label: t("call.duration"), value: formatDuration(c.duration_s) },
  ];
  const techFacts = [
    { label: t("call.answered"), value: dateTime(c.answered_at) },
    { label: t("call.ended"), value: dateTime(c.ended_at) },
    { label: t("call.billed"), value: formatDuration(c.billed_duration_s) },
    {
      label: t("call.providerCharge"),
      value: c.cost_amount != null ? `${c.cost_amount} ${c.cost_currency ?? t("call.noCurrency")}` : "—",
    },
    { label: t("call.hangup"), value: [c.hangup_cause, c.hangup_source].filter(Boolean).join(" · ") || "—" },
    ...(me?.platform_admin ? [{ label: t("call.provider"), value: c.provider }] : []),
    { label: t("call.providerId"), value: <span className="break-all">{c.provider_call_id ?? "—"}</span> },
  ];

  const main = (
    <>
      {(live || talked) && (
        <Card title={t("call.analysis")}>
          <AnalysisPanel callId={c.id} ended={!live} canCorrect={canCorrect} canRerun={canListen} />
        </Card>
      )}
      {(live || talked) && (
        <Card title={t("call.recording")}>
          {c.recordings.length === 0 ? (
            <Empty>{live ? t("call.recordingLater") : t("call.noRecording")}</Empty>
          ) : (
            <ul>
              {c.recordings.map((r, i) => (
                <RecordingRow
                  key={r.id}
                  callId={c.id}
                  rec={r}
                  canListen={canListen}
                  primary={i === firstStored}
                  onTime={setPlayMs}
                  handle={player}
                />
              ))}
            </ul>
          )}
        </Card>
      )}
      {(live || talked) && (
        <Card title={t("call.transcript")}>
          {c.transcript.length === 0 ? (
            <Empty>{t("call.noTranscript")}</Empty>
          ) : (
            <TranscriptView
              segments={c.transcript}
              playMs={playMs}
              onSeek={playMs === null ? undefined : (ms) => player.current?.seek(ms)}
              speakerLabel={(s) => t(`call.speaker.${s}`, { defaultValue: s })}
            />
          )}
        </Card>
      )}
    </>
  );

  const side = (
    <>
      <Card title={t("call.details")}>
        <DetailList layout="rows" items={facts} />
      </Card>
      {(c.appointments ?? []).length > 0 && (
        <Card title={t("nav.calendar")}>
          <ul className="flex flex-col gap-2 text-sm">
            {c.appointments?.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-2 rounded-card border border-line px-3 py-2">
                <Link to="/calendar" className="font-medium text-accent hover:underline">
                  {formatDay(a.date, { weekday: "short", day: "numeric", month: "short" })}, {formatTime(a.time)}
                </Link>
                <span>{[a.name, a.details].filter(Boolean).join(" · ")}</span>
                <span className="text-xs text-muted">· {label(a.status)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {(c.followups.length > 0 || canCorrect) && (
        <Card
          title={t("call.followups")}
          action={
            canCorrect && (
              <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>
                {t("followups.addShort")}
              </Button>
            )
          }
        >
            {c.followups.length === 0 && <Empty>{t("followups.noneYet")}</Empty>}
            <ul className="flex flex-col gap-2 text-sm">
              {c.followups.map((f) => (
                <li key={f.id} className="flex flex-wrap items-center gap-2 rounded-card border border-line px-3 py-2">
                  <Badge>{t(`followups.kinds.${f.kind}`, { defaultValue: label(f.kind) })}</Badge>
                  <span>{f.details}</span>
                  {f.requested_time && <span className="text-muted">· {dateTime(f.requested_time)}</span>}
                  <span className="text-xs text-muted">· {label(f.status)}</span>
                </li>
              ))}
            </ul>
        </Card>
      )}
    </>
  );

  const technical = (
    <details className="group rounded-card border border-line bg-surface shadow-card">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3.5 text-[15px] font-semibold select-none">
        <ChevronRight className="size-4 text-muted transition-transform group-open:rotate-90" aria-hidden />
        {t("call.technical")}
        <span className="text-sm font-normal text-muted">{t("call.technicalHint")}</span>
      </summary>
      <div className={cn("grid items-start gap-6 border-t border-line p-5", !compact && "xl:grid-cols-2")}>
      <Card title={t("call.costTitle")}>
        {c.cost ? <CostBreakdown cost={c.cost} /> : <Empty>{live ? t("call.costLater") : t("call.costNone")}</Empty>}
      </Card>
      <Card title={t("call.latency")}>
        {c.turn_metrics.length === 0 ? (
          <Empty>{t("call.noLatency")}</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <caption className="sr-only">{t("call.latency")}</caption>
              <thead className="text-left text-xs text-muted">
                <tr>
                  <th className="py-1 font-medium">{t("call.turn")}</th>
                  <th className="py-1 font-medium">{t("call.stt")}</th>
                  <th className="py-1 font-medium">{t("call.llm")}</th>
                  <th className="py-1 font-medium">{t("call.tts")}</th>
                  <th className="py-1 font-medium">{t("call.total")}</th>
                </tr>
              </thead>
              <tbody>
                {c.turn_metrics.map((m) => (
                  <tr key={m.turn_no} className="border-t border-line">
                    <td className="py-1.5">{m.turn_no}</td>
                    <td>{m.stt_final_ms ?? "—"} ms</td>
                    <td>{m.llm_first_token_ms ?? "—"} ms</td>
                    <td>{m.tts_first_byte_ms ?? "—"} ms</td>
                    <td className={m.total_ms > 1000 ? "font-semibold text-warn" : "font-semibold"}>{m.total_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card title={t("call.history")}>
        {c.events.length === 0 ? (
          <Empty>{t("call.noEvents")}</Empty>
        ) : (
          <Timeline
            items={c.events.map((e, i) => ({
              key: String(i),
              muted: e.ignored,
              title: `${e.from_status ? `${label(e.from_status)} → ` : ""}${label(e.to_status)}`,
              meta: [dateTime(e.occurred_at), e.source, e.reason, e.ignored ? t("call.ignored") : null].filter(Boolean).join(" · "),
            }))}
          />
        )}
      </Card>
      <Card title={t("call.webhooks")}>
        {c.webhooks.length === 0 ? (
          <Empty>{t("call.noWebhooks")}</Empty>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {c.webhooks.map((w) => (
              <li key={w.id}>
                <details>
                  <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                    <span className="font-medium">{w.event_type}</span>
                    <StatusPill tone={w.signature_valid ? "ok" : "bad"}>
                      {w.signature_valid ? t("call.signatureOk") : t("call.signatureBad")}
                    </StatusPill>
                    <span className="text-xs text-muted">{dateTime(w.received_at)}</span>
                    {w.process_error && <span className="text-xs text-bad">{w.process_error}</span>}
                  </summary>
                  <pre className="mt-2 overflow-x-auto rounded-control bg-surface-2 p-3 text-xs">{JSON.stringify(w.payload, null, 2)}</pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {c.usage.length > 0 && (
        <Card title={t("call.usage")}>
          <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            {c.usage.map((u) => (
              <li key={u.metric}>
                <span className="text-muted">{label(u.metric)}:</span> {u.quantity} {u.unit}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Card title={t("call.phoneFacts")}>
        <DetailList layout="rows" items={techFacts} />
      </Card>
      </div>
    </details>
  );

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill tone={callStatusTone(c.status)}>{label(c.status)}</StatusPill>
        {c.outcome && c.outcome !== c.status && <StatusPill tone={outcomeTone(c.outcome)}>{label(c.outcome)}</StatusPill>}
        {live && <span className="text-xs text-muted">{t("call.liveNote")}</span>}
      </div>
      <CallProblem call={c} />
      {adding && <AddFollowUp from={{ call_id: c.id }} onClose={() => setAdding(false)} />}
      {(live || talked) && (
        <div className={compact ? "grid grid-cols-2 gap-3" : "grid grid-cols-2 gap-3 md:grid-cols-4"}>
          <StatTile label={t("call.talkTime")} value={formatDuration(c.duration_s)} note={t("call.billedNote", { time: formatDuration(c.billed_duration_s) })} />
          <StatTile label={t("call.endReason")} value={c.end_reason ? label(c.end_reason) : "—"} note={c.ended_at ? dateTime(c.ended_at) : undefined} />
          <StatTile label={t("call.turns")} value={c.turn_metrics.length || "—"} note={t("call.lines", { count: c.transcript.length })} />
          <StatTile
            label={t("call.cost")}
            value={c.cost ? formatInr(c.cost.total_inr) : "—"}
            note={c.cost?.per_minute_inr ? t("call.perMinute", { amount: formatInr(c.cost.per_minute_inr) }) : undefined}
          />
        </div>
      )}
      {compact || !(live || talked) ? (
        <div className="flex flex-col gap-6">
          {main}
          {side}
        </div>
      ) : (
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
          <div className="flex min-w-0 flex-col gap-6">{main}</div>
          <aside className="flex min-w-0 flex-col gap-6" aria-label={t("call.facts")}>
            {side}
          </aside>
        </div>
      )}
      {technical}
    </div>
  );
}
