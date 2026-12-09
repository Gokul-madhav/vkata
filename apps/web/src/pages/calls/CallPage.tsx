import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState, type ReactNode, type RefObject } from "react";
import { Link, useParams } from "react-router";

import { atLeast } from "../../api/auth";
import {
  formatDateTime,
  formatDuration,
  formatInr,
  getCall,
  getRecordingUrl,
  humanize,
  LIVE_STATUSES,
  statusTone,
  type CallCost,
  type CallDetail,
  type CostLine,
  type Recording,
} from "../../api/calls";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { PageHeader, Panel } from "../../components/ui/Page";
import { StatTile } from "../../components/charts";
import { AnalysisPanel } from "./AnalysisPanel";

function Section({ title, children, id }: { title: string; children: ReactNode; id?: string }) {
  return (
    <Panel title={title} id={id} className="scroll-mt-6">
      {children}
    </Panel>
  );
}

function clock(ms: number): string {
  const t = Math.floor(ms / 1000);
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted">{children}</p>;
}

function Facts({ call }: { call: CallDetail }) {
  const rows: [string, ReactNode][] = [
    ["From", call.from_e164 ?? "—"],
    ["To", call.to_masked],
    ["Provider", call.provider],
    [
      "Contact",
      call.contact ? (
        <Link to={`/contacts/${call.contact.id}`} className="text-accent hover:underline">
          {call.contact.name}
        </Link>
      ) : (
        "—"
      ),
    ],
    [
      "Campaign",
      call.campaign ? (
        <Link to={`/campaigns/${call.campaign.id}`} className="text-accent hover:underline">
          {call.campaign.name}
        </Link>
      ) : (
        "Test call"
      ),
    ],
    [
      "Agent",
      call.agent ? (
        <Link
          to={`/agents/${call.agent.id}`}
          className="text-accent hover:underline"
        >{`${call.agent.name} v${call.agent.version_no}`}</Link>
      ) : (
        "—"
      ),
    ],
    ["Queued", formatDateTime(call.queued_at)],
    ["Answered", formatDateTime(call.answered_at)],
    ["Ended", formatDateTime(call.ended_at)],
    ["Duration", formatDuration(call.duration_s)],
    ["Billed", formatDuration(call.billed_duration_s)],
    [
      "Total cost",
      call.cost ? (
        <a href="#cost" className="text-accent hover:underline">
          {formatInr(call.cost.total_inr)}
        </a>
      ) : (
        "—"
      ),
    ],
    [
      "Provider charge",
      call.cost_amount != null
        ? `${call.cost_amount} ${call.cost_currency ?? "USD (Plivo sends no currency)"}`
        : "—",
    ],
    [
      "Hangup",
      [call.hangup_cause, call.hangup_source].filter(Boolean).join(" · ") ||
        "—",
    ],
    ["End reason", call.end_reason ? humanize(call.end_reason) : "—"],
    ["Provider call ID", call.provider_call_id ?? "—"],
  ];
  return (
    <dl className="-my-1.5 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-4 border-b border-line py-2 last:border-0">
          <dt className="shrink-0 text-muted">{k}</dt>
          <dd className="min-w-0 text-right font-medium break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

const BASIS: Record<
  CostLine["basis"],
  { label: string; tone: "ok" | "neutral" | "warn" }
> = {
  billed: { label: "Billed", tone: "ok" },
  estimate: { label: "Estimate", tone: "neutral" },
  share: { label: "Share", tone: "neutral" },
  unpriced: { label: "No price", tone: "warn" },
};

function CostBreakdown({ cost }: { cost: CallCost }) {
  return (
    <div className="flex flex-col gap-3">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-muted">
          <tr>
            <th className="pb-2 font-medium">Item</th>
            <th className="hidden pb-2 font-medium md:table-cell">
              How it is worked out
            </th>
            <th className="pb-2 font-medium">Type</th>
            <th className="pb-2 text-right font-medium">Amount</th>
          </tr>
        </thead>
        <tbody>
          {cost.lines.map((l) => (
            <tr key={l.key} className="border-t border-line align-top">
              <td className="py-2 pr-3 font-medium">
                {l.label}
                <p className="text-xs font-normal text-muted md:hidden">
                  {l.detail}
                </p>
              </td>
              <td className="hidden py-2 pr-3 text-muted md:table-cell">
                {l.detail}
              </td>
              <td className="py-2 pr-3">
                <Badge tone={BASIS[l.basis].tone}>{BASIS[l.basis].label}</Badge>
              </td>
              <td className="py-2 text-right tabular-nums">
                {formatInr(l.amount_inr, 4)}
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-line font-semibold">
            <td className="py-2">Total</td>
            <td className="hidden md:table-cell" />
            <td />
            <td className="py-2 text-right tabular-nums">
              {formatInr(cost.total_inr)}
              <span className="block text-xs font-normal text-muted">
                ≈ ${cost.total_usd}
              </span>
            </td>
          </tr>
        </tfoot>
      </table>
      <p className="text-xs text-muted">
        {cost.per_minute_inr && (
          <>{formatInr(cost.per_minute_inr)} per minute of call. </>
        )}
        Billed = the phone company&apos;s own charge. Estimate = usage × list
        price (no GST, discounts or free tiers). Share = hosting and
        phone-number rental spread over a month&apos;s calls. Dollar prices use
        ₹{cost.usd_inr} per $1.
      </p>
      {cost.notes.length > 0 && (
        <ErrorAlert title="Not counted" lines={cost.notes} />
      )}
    </div>
  );
}

function RecordingRow({
  callId,
  rec,
  canListen,
  audioRef,
  onTime,
}: {
  callId: string;
  rec: Recording;
  canListen: boolean;
  audioRef?: RefObject<HTMLAudioElement | null>;
  onTime?: (ms: number) => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const link = useMutation({
    mutationFn: () => getRecordingUrl(callId, rec.id),
    onSuccess: (r) => setUrl(r.url),
  });
  return (
    <li className="flex flex-col gap-2 border-b border-line py-2 first:pt-0 last:border-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Badge
          tone={rec.stored ? "ok" : rec.status === "failed" ? "bad" : "warn"}
        >
          {humanize(rec.status)}
        </Badge>
        <span className="tabular-nums">{formatDuration(rec.duration_s)}</span>
        {rec.size_bytes != null && (
          <span className="text-muted">
            {Math.round(rec.size_bytes / 1024)} KB
          </span>
        )}
        {rec.last_error && <span className="text-bad">{rec.last_error}</span>}
        {rec.stored && canListen && !url && (
          <Button size="sm" variant="primary" onClick={() => link.mutate()} disabled={link.isPending}>
            {link.isPending ? "Loading…" : "Listen"}
          </Button>
        )}
      </div>
      {url && (
        <audio
          ref={audioRef}
          controls
          src={url}
          className="w-full"
          onLoadedMetadata={() => onTime?.(0)}
          onTimeUpdate={(e) => onTime?.(e.currentTarget.currentTime * 1000)}
        />
      )}
      <ErrorAlert lines={link.isError ? errorLines(link.error) : []} />
    </li>
  );
}

export function CallPage() {
  const { callId = "" } = useParams();
  const { org } = useAuth();
  const canListen = org ? atLeast(org.role, "manager") : false;
  const canCorrect = org ? atLeast(org.role, "agent") : false;
  // Phase 8: recording playback position, to highlight the transcript line being heard.
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playMs, setPlayMs] = useState<number | null>(null);
  const call = useQuery({
    queryKey: ["calls", "detail", callId],
    queryFn: () => getCall(callId),
    refetchInterval: (q) =>
      q.state.data && LIVE_STATUSES.includes(q.state.data.status)
        ? 2000
        : false,
  });

  if (call.isPending) {
    return (
      <div className="flex flex-col gap-3">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-40" />
      </div>
    );
  }
  if (call.isError) return <ErrorAlert lines={errorLines(call.error)} />;
  const c = call.data;
  const live = LIVE_STATUSES.includes(c.status);
  const firstStored = c.recordings.findIndex((r) => r.stored);
  // The line being heard: the last one that started at or before the playback position.
  const playingSeq =
    playMs === null
      ? null
      : c.transcript.reduce<number | null>(
          (cur, seg) =>
            seg.start_ms !== null && seg.start_ms <= playMs ? seg.seq : cur,
          null,
        );

  return (
    <section aria-labelledby="call-title" className="flex flex-col gap-6">
      <PageHeader
        id="call-title"
        back={{ to: "/calls", label: "Calls" }}
        title={`Call to ${c.to_masked}`}
        badges={<Badge tone={statusTone(c.status)}>{humanize(c.status)}</Badge>}
        meta={
          <span className="flex flex-wrap gap-x-2">
            <span>{c.campaign ? c.campaign.name : "Test call"}</span>
            {c.agent && <span>· {c.agent.name} v{c.agent.version_no}</span>}
            <span>· {formatDateTime(c.queued_at)}</span>
          </span>
        }
        description={live ? "Live: this page refreshes every 2 seconds." : undefined}
      />

      {c.blocked_reasons.length > 0 && (
        <ErrorAlert title="Blocked by the compliance gate" lines={c.blocked_reasons.map(humanize)} />
      )}
      {c.error && (
        <ErrorAlert
          title="Error"
          lines={[typeof c.error.message === "string" ? c.error.message : JSON.stringify(c.error)]}
        />
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Talk time" value={formatDuration(c.duration_s)} hint={`Billed ${formatDuration(c.billed_duration_s)}`} />
        <StatTile label="Outcome" value={c.outcome ? humanize(c.outcome) : "—"} hint={c.end_reason ? humanize(c.end_reason) : undefined} />
        <StatTile label="Turns" value={c.turn_metrics.length || "—"} hint={`${c.transcript.length} transcript lines`} />
        <StatTile label="Cost" value={c.cost ? formatInr(c.cost.total_inr) : "—"} hint={c.cost?.per_minute_inr ? `${formatInr(c.cost.per_minute_inr)} per minute` : undefined} />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Section title="Recording">
            {c.recordings.length === 0 ? (
              <Empty>
                {live
                  ? "The recording appears here about a minute after the call ends."
                  : "No recording for this call."}
              </Empty>
            ) : (
              <ul>
                {c.recordings.map((r, i) => (
                  <RecordingRow
                    key={r.id}
                    callId={c.id}
                    rec={r}
                    canListen={canListen}
                    audioRef={i === firstStored ? audioRef : undefined}
                    onTime={i === firstStored ? setPlayMs : undefined}
                  />
                ))}
              </ul>
            )}
          </Section>

          <Section title="Transcript">
            {c.transcript.length === 0 ? (
              <Empty>
                No transcript for this call. Transcripts are written by the voice
                engine during the conversation.
              </Empty>
            ) : (
              <ol className="flex flex-col gap-3 text-sm">
                {c.transcript.map((s) => (
                  <li
                    key={s.seq}
                    id={`seg-${s.seq}`}
                    aria-current={s.seq === playingSeq ? "true" : undefined}
                    className={`flex gap-3 rounded-lg p-0.5 ${s.speaker === "agent" ? "" : "flex-row-reverse text-right"} ${
                      s.seq === playingSeq ? "ring-2 ring-accent" : ""
                    }`}
                  >
                    <span className="flex w-14 shrink-0 flex-col text-xs font-semibold text-muted uppercase">
                      {s.speaker}
                      {s.start_ms !== null && (
                        <button
                          type="button"
                          className="font-normal normal-case tabular-nums hover:underline disabled:no-underline"
                          disabled={playMs === null}
                          title={
                            playMs !== null
                              ? "Play from here"
                              : "Open the recording (Listen) to play from here"
                          }
                          onClick={() => {
                            if (audioRef.current && s.start_ms !== null) {
                              audioRef.current.currentTime = s.start_ms / 1000;
                              void audioRef.current.play();
                            }
                          }}
                        >
                          {clock(s.start_ms)}
                        </button>
                      )}
                    </span>
                    <p
                      className={`max-w-[80%] rounded-2xl px-3.5 py-2 text-left ${
                        s.speaker === "agent" ? "rounded-tl-sm bg-surface-2" : "rounded-tr-sm bg-accent/10"
                      }`}
                    >
                      {s.text}
                      {s.interrupted && (
                        <span className="ml-2 text-xs text-muted">
                          (interrupted)
                        </span>
                      )}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Section>

          <Section title="Call analysis">
            <AnalysisPanel
              callId={c.id}
              ended={!live}
              canCorrect={canCorrect}
              canRerun={canListen}
            />
          </Section>

          <Section title="Cost of this call" id="cost">
              {c.cost ? (
                <CostBreakdown cost={c.cost} />
              ) : (
                <Empty>
                  {live
                    ? "The cost is worked out when the call ends."
                    : "This call never reached the phone network, so it cost nothing."}
                </Empty>
              )}
          </Section>

          <Section title="Response time per turn">
            {c.turn_metrics.length === 0 ? (
              <Empty>No latency measurements for this call.</Empty>
            ) : (
              <table className="w-full text-sm tabular-nums">
                <thead className="text-left text-xs text-muted">
                  <tr>
                    <th className="py-1 font-medium">Turn</th>
                    <th className="py-1 font-medium">Speech-to-text</th>
                    <th className="py-1 font-medium">LLM first token</th>
                    <th className="py-1 font-medium">Voice first byte</th>
                    <th className="py-1 font-medium">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {c.turn_metrics.map((t) => (
                    <tr key={t.turn_no} className="border-t border-line">
                      <td className="py-1.5">{t.turn_no}</td>
                      <td>{t.stt_final_ms ?? "—"} ms</td>
                      <td>{t.llm_first_token_ms ?? "—"} ms</td>
                      <td>{t.tts_first_byte_ms ?? "—"} ms</td>
                      <td
                        className={
                          t.total_ms > 1000
                            ? "font-semibold text-warn"
                            : "font-semibold"
                        }
                      >
                        {t.total_ms} ms
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Section>
        </div>

        <aside className="flex min-w-0 flex-col gap-6" aria-label="Call facts">
          <Section title="Details">
            <Facts call={c} />
          </Section>

          <Section title="Status history">
            {c.events.length === 0 ? (
              <Empty>No status changes yet.</Empty>
            ) : (
              <ol className="relative ml-1.5 flex flex-col gap-3 border-l border-line pl-4 text-sm">
                {c.events.map((e, i) => (
                  <li key={i} className={`relative ${e.ignored ? "opacity-50" : ""}`}>
                    <span
                      aria-hidden
                      className={`absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-surface ${
                        i === c.events.length - 1 ? "bg-accent" : "bg-line"
                      }`}
                    />
                    <p className="font-medium">
                      {e.from_status ? `${humanize(e.from_status)} → ` : ""}
                      {humanize(e.to_status)}
                    </p>
                    <p className="text-xs text-muted">
                      <span className="tabular-nums">{formatDateTime(e.occurred_at)}</span> · {e.source}
                      {e.reason ? ` · ${e.reason}` : ""}
                      {e.ignored ? " · ignored" : ""}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Section>

          <Section title="Follow-ups from this call">
            {c.followups.length === 0 ? (
              <Empty>The agent created no follow-ups.</Empty>
            ) : (
              <ul className="flex flex-col gap-2 text-sm">
                {c.followups.map((f) => (
                  <li key={f.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-line px-3 py-2">
                    <Badge tone="neutral">{humanize(f.kind)}</Badge>
                    <span>{f.details}</span>
                    {f.requested_time && (
                      <span className="text-muted">· {formatDateTime(f.requested_time)}</span>
                    )}
                    <span className="text-xs text-muted">
                      · {humanize(f.status)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          <Section title="Provider webhooks">
            {c.webhooks.length === 0 ? (
              <Empty>No webhooks received.</Empty>
            ) : (
              <ul className="flex flex-col gap-1 text-sm">
                {c.webhooks.map((w) => (
                  <li key={w.id}>
                    <details>
                      <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                        <span className="font-medium">{w.event_type}</span>
                        <Badge tone={w.signature_valid ? "ok" : "bad"}>
                          {w.signature_valid ? "Signature valid" : "Bad signature"}
                        </Badge>
                        <span className="text-xs text-muted">
                          {formatDateTime(w.received_at)}
                        </span>
                        {w.process_error && (
                          <span className="text-xs text-bad">
                            {w.process_error}
                          </span>
                        )}
                      </summary>
                      <pre className="mt-2 overflow-x-auto rounded-lg bg-surface-2 p-3 text-xs">
                        {JSON.stringify(w.payload, null, 2)}
                      </pre>
                    </details>
                  </li>
                ))}
              </ul>
            )}
          </Section>

          {c.usage.length > 0 && (
            <Section title="Usage">
              <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
                {c.usage.map((u) => (
                  <li key={u.metric}>
                    <span className="text-muted">{humanize(u.metric)}:</span>{" "}
                    {u.quantity} {u.unit}
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </aside>
      </div>
    </section>
  );
}
