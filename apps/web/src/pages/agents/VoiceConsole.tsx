import { useEffect, useRef, useState } from "react";

import { startVoiceTest } from "../../api/agents";
import { errorLines } from "../../api/client";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { VoiceCall, type VoiceEvent } from "../../lib/voiceCall";

type Line =
  | {
      kind: "user" | "agent";
      text: string;
      latency?: number;
      interrupted?: boolean;
    }
  | { kind: "note"; text: string };

type Status = "idle" | "connecting" | "live";

const END_REASONS: Record<string, string> = {
  completed: "The agent ended the call.",
  not_interested: "The agent ended the call (not interested).",
  callback_requested: "The agent ended the call (callback requested).",
  wrong_number: "The agent ended the call (wrong number).",
  opt_out:
    "Opted out: on a real call the number would now be on the do-not-call list.",
  transferred: "The call would now be transferred to a person.",
  silence: "Ended after silence.",
  max_duration: "Ended at the maximum call duration.",
  technical: "Ended because of a technical problem.",
  vendor_credits:
    "Ended because of a problem with the voice service. Please contact Vakta support.",
  shutdown: "Ended because the voice server restarted.",
  caller_hung_up: "You hung up.",
};

const TOOL_LABELS: Record<string, string> = {
  retrieve_knowledge: "Looked up the knowledge base",
  send_information: "Would create a follow-up: send information",
  check_slots: "Looked at the free times in the calendar",
  book_slot:
    "Would book this slot in the calendar (a test books nothing)",
  record_opt_out: "Would record an opt-out",
  transfer_to_human: "Asked to transfer to a person (not in a test)",
};

function closeMessage(code: number): string {
  if (code === 1008)
    return "The voice server refused the session (expired ticket or this site isn't allowed).";
  if (code === 1011)
    return "The voice server couldn't start the agent (check its vendor API keys).";
  if (code === 1013)
    return "The voice server is busy or restarting. Try again in a moment.";
  return "";
}

export function VoiceConsole({
  agentId,
  versionId,
}: {
  agentId: string;
  versionId: string | null;
}) {
  const [status, setStatus] = useState<Status>("idle");
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState<string[] | null>(null);
  const [headphones, setHeadphones] = useState(false);
  const [level, setLevel] = useState({ mic: 0, agent: 0 });
  const call = useRef<VoiceCall | null>(null);
  const pendingLatency = useRef<number | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => () => call.current?.stop(), []);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [lines]);

  function add(line: Line) {
    setLines((prev) => [...prev, line]);
  }

  function onEvent(event: VoiceEvent) {
    switch (event.type) {
      case "user":
        add({ kind: "user", text: event.text });
        break;
      case "agent":
        add({
          kind: "agent",
          text: event.text,
          latency: pendingLatency.current ?? undefined,
          interrupted: event.interrupted,
        });
        pendingLatency.current = null;
        break;
      case "latency":
        if (event.turn > 0) pendingLatency.current = event.ms;
        break;
      case "tool":
        add({ kind: "note", text: TOOL_LABELS[event.name] ?? event.name });
        break;
      case "ending":
      case "ended":
        add({
          kind: "note",
          text: END_REASONS[event.reason] ?? `Call ended (${event.reason}).`,
        });
        break;
      case "error":
        setError([event.text]);
        break;
      default:
        break;
    }
  }

  async function start() {
    setError(null);
    setLines([]);
    setStatus("connecting");
    try {
      const session = await startVoiceTest(agentId, versionId);
      const c = new VoiceCall(
        {
          onEvent,
          onLevel: (mic, agent) => setLevel({ mic, agent }),
          onClose: (code) => {
            call.current = null;
            setStatus("idle");
            setLevel({ mic: 0, agent: 0 });
            const message = closeMessage(code);
            if (message) setError([message]);
          },
        },
        headphones,
      );
      call.current = c;
      await c.start(session.ws_url, session.ticket);
      setStatus("live");
    } catch (e) {
      call.current?.stop();
      call.current = null;
      setStatus("idle");
      setError(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? [
              "Microphone access was blocked. Allow it for this site and try again.",
            ]
          : errorLines(e),
      );
    }
  }

  function hangUp() {
    call.current?.stop();
    call.current = null;
    setStatus("idle");
    setLevel({ mic: 0, agent: 0 });
    add({ kind: "note", text: "You hung up." });
  }

  return (
    <Card className="flex min-h-[28rem] flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold">Voice call</h2>
        <label className="flex items-center gap-2 text-xs text-muted">
          <input
            type="checkbox"
            checked={headphones}
            disabled={status !== "idle"}
            onChange={(e) => setHeadphones(e.target.checked)}
          />
          I'm using headphones (lets me talk over the agent)
        </label>
      </div>
      <Alert tone="info" title="Test mode">
        Real voice pipeline (speech recognition, the agent's model and voice,
        knowledge). Nothing is dialled or saved, and opt-outs, follow-ups and
        transfers are only shown, not carried out.
      </Alert>
      <div className="flex items-center gap-3">
        {status === "live" ? (
          <Button variant="primary" onClick={hangUp}>
            Hang up
          </Button>
        ) : (
          <Button
            variant="primary"
            onClick={() => void start()}
            disabled={status === "connecting"}
          >
            {status === "connecting" ? "Connecting…" : "Start voice call"}
          </Button>
        )}
        {status === "live" && (
          <div
            className="flex items-center gap-2 text-xs text-muted"
            aria-hidden="true"
          >
            <span>You</span>
            <span className="h-2 w-16 overflow-hidden rounded bg-surface-2">
              <span
                className="block h-full bg-accent"
                style={{ width: `${Math.min(100, level.mic * 160)}%` }}
              />
            </span>
            <span>{level.agent ? "Agent speaking" : "Listening"}</span>
          </div>
        )}
      </div>
      {error && <ErrorAlert lines={error} />}
      <div
        className="flex flex-1 flex-col gap-2 overflow-y-auto"
        aria-live="polite"
      >
        {lines.length === 0 && status === "idle" && (
          <p className="text-sm text-muted">
            Press Start, allow the microphone, and talk as the caller would. The
            agent speaks its disclosures first.
          </p>
        )}
        {lines.map((line, i) =>
          line.kind === "note" ? (
            <p key={i} className="text-center text-xs text-muted">
              {line.text}
            </p>
          ) : (
            <div
              key={i}
              className={`flex ${line.kind === "agent" ? "justify-start" : "justify-end"}`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm ${line.kind === "agent" ? "bg-surface-2" : "bg-accent text-accent-ink"}`}
              >
                <span className="sr-only">
                  {line.kind === "agent" ? "Agent: " : "You: "}
                </span>
                {line.text}
                {(line.latency !== undefined || line.interrupted) && (
                  <span className="ml-2 text-xs text-muted">
                    {line.latency !== undefined && `${line.latency} ms`}
                    {line.interrupted && " · interrupted"}
                  </span>
                )}
              </div>
            </div>
          ),
        )}
        <div ref={end} />
      </div>
    </Card>
  );
}
