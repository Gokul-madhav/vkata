import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic, PhoneOff, RotateCcw, Send } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

import { getAgent, getVersion, listVersions, startVoiceTest, testChat, type ChatMessage, type TestChatResponse } from "../../api/agents";
import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  Card,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  SegmentedControl,
  Select,
  Switch,
  cn,
} from "../../components/kit";
import { credits } from "../../lib/format";
import { VoiceCall, type VoiceEvent } from "../../lib/voiceCall";
import { PhoneCallPanel } from "../calls/PhoneCall";

const DRAFT = "draft";
/** Whom the api lets the agent greet in a test (agents/personalize.py TEST_NAME). */
const TEST_NAME = "Ravi";

function Bubble({ agent, text, note }: { agent: boolean; text: string; note?: string }) {
  const { t } = useTranslation();
  return (
    <div className={cn("flex", agent ? "justify-start" : "justify-end")}>
      <div className={cn("max-w-[85%] rounded-2xl px-3.5 py-2 text-sm", agent ? "rounded-tl-sm bg-surface-2" : "rounded-tr-sm bg-accent text-accent-ink")}>
        <span className="sr-only">{agent ? t("test.agentSays") : t("test.youSay")}</span>
        {text}
        {note && <span className="ml-2 text-xs opacity-70">({note})</span>}
      </div>
    </div>
  );
}

function Retrieved({ result }: { result: TestChatResponse | null }) {
  const { t } = useTranslation();
  if (!result) return <p className="text-sm text-muted">{t("test.knowledgeIdle")}</p>;
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        {t("test.stats", { s: (result.latency_ms / 1000).toFixed(1) })}
        {result.credits ? ` · ${t("test.credits", { n: credits(result.credits) })}` : ""}
      </p>
      <Notice tone="warn" title={result.retrieval_error ? t("test.searchFailed") : undefined} lines={result.retrieval_error ? [result.retrieval_error] : []} />
      {result.retrieved.length === 0 && !result.retrieval_error && <p className="text-sm text-muted">{t("test.noMatch")}</p>}
      <ol className="flex flex-col gap-2">
        {result.retrieved.map((c) => (
          <li key={c.chunk_id} className={cn("rounded-control border px-3 py-2 text-sm", c.used ? "border-accent bg-surface-2" : "border-line opacity-70")}>
            <p className="mb-1 text-xs text-muted">
              {t("knowledge.hit", { doc: c.document_title, part: c.seq + 1, score: c.score.toFixed(2) })} ·{" "}
              {c.used ? t("test.used") : t("test.notUsed")}
            </p>
            <p className="line-clamp-6 whitespace-pre-line">{c.content}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Read the credits again after a test used some. */
function useCreditsRefresh(): () => void {
  const qc = useQueryClient();
  return () => {
    for (const key of ["billing", "billing-details"]) void qc.invalidateQueries({ queryKey: [key] });
  };
}

function TextConsole({ agentId, greeting, versionId }: { agentId: string; greeting: string; versionId: string | null }) {
  const { t } = useTranslation();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [last, setLast] = useState<TestChatResponse | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const refreshCredits = useCreditsRefresh();
  const send = useMutation({
    mutationFn: (history: ChatMessage[]) => testChat(agentId, history, versionId),
    onSuccess: (result, history) => {
      setLast(result);
      refreshCredits();
      setMessages([...history, { role: "assistant", content: result.reply || t("test.noReply") }]);
    },
  });
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [messages, send.isPending]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || send.isPending) return;
    const history: ChatMessage[] = [...messages, { role: "user", content: text }];
    setMessages(history);
    setInput("");
    send.mutate(history);
  }

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
      <Card
        title={t("test.conversation")}
        action={
          <Button
            size="sm"
            variant="ghost"
            icon={<RotateCcw className="size-4" aria-hidden />}
            onClick={() => {
              setMessages([]);
              setLast(null);
              send.reset();
            }}
          >
            {t("test.startOver")}
          </Button>
        }
      >
        <div className="flex min-h-[24rem] flex-col gap-3">
          <div className="flex flex-1 flex-col gap-2 overflow-y-auto" aria-live="polite">
            {greeting && <Bubble agent text={greeting.replaceAll("{{name}}", TEST_NAME)} note={t("test.greeting")} />}
            {greeting.includes("{{name}}") && <p className="text-xs text-muted">{t("test.sampleName", { name: TEST_NAME })}</p>}
            {messages.map((m, i) => (
              <Bubble key={i} agent={m.role === "assistant"} text={m.content} />
            ))}
            {send.isPending && <p className="text-xs text-muted">{t("test.replying")}</p>}
            <div ref={end} />
          </div>
          <Notice tone="bad" lines={send.isError ? errorLines(send.error) : []} />
          <form onSubmit={submit} className="flex gap-2">
            <Input aria-label={t("test.yourMessage")} placeholder={t("test.typeHint")} value={input} maxLength={2000} onChange={(e) => setInput(e.target.value)} />
            <Button type="submit" disabled={!input.trim() || send.isPending || messages.length >= 39} icon={<Send className="size-4" aria-hidden />}>
              {t("test.send")}
            </Button>
          </form>
        </div>
      </Card>
      <Card title={t("test.knowledgeUsed")}>
        <Retrieved result={last} />
      </Card>
    </div>
  );
}

type Line = { kind: "user" | "agent"; text: string; latency?: number; interrupted?: boolean } | { kind: "note"; text: string };

function closeKey(code: number): string | null {
  return code === 1008 ? "voice.close1008" : code === 1011 ? "voice.close1011" : code === 1013 ? "voice.close1013" : null;
}

function VoiceConsole({ agentId, versionId }: { agentId: string; versionId: string | null }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<"idle" | "connecting" | "live">("idle");
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState<string[]>([]);
  const [headphones, setHeadphones] = useState(false);
  const [level, setLevel] = useState({ mic: 0, agent: 0 });
  const call = useRef<VoiceCall | null>(null);
  const refreshCredits = useCreditsRefresh();
  const pendingLatency = useRef<number | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => () => call.current?.stop(), []);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [lines]);
  const add = (line: Line) => setLines((prev) => [...prev, line]);

  function onEvent(event: VoiceEvent) {
    if (event.type === "user") add({ kind: "user", text: event.text });
    else if (event.type === "agent") {
      add({ kind: "agent", text: event.text, latency: pendingLatency.current ?? undefined, interrupted: event.interrupted });
      pendingLatency.current = null;
    } else if (event.type === "latency") {
      if (event.turn > 0) pendingLatency.current = event.ms;
    } else if (event.type === "tool") add({ kind: "note", text: t(`voice.tool.${event.name}`, { defaultValue: event.name }) });
    else if (event.type === "ending" || event.type === "ended")
      add({ kind: "note", text: t(`voice.end.${event.reason}`, { defaultValue: t("voice.endedOther", { reason: event.reason }) }) });
    else if (event.type === "error") setError([event.text]);
  }

  async function start() {
    setError([]);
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
            // The voice engine reports what the call used just after it ends.
            window.setTimeout(refreshCredits, 3000);
            setStatus("idle");
            setLevel({ mic: 0, agent: 0 });
            const key = closeKey(code);
            if (key) setError([t(key)]);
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
      setError(e instanceof DOMException && e.name === "NotAllowedError" ? [t("voice.micBlocked")] : errorLines(e));
    }
  }

  function hangUp() {
    call.current?.stop();
    window.setTimeout(refreshCredits, 3000);
    call.current = null;
    setStatus("idle");
    setLevel({ mic: 0, agent: 0 });
    add({ kind: "note", text: t("voice.end.caller_hung_up") });
  }

  return (
    <Card title={t("voice.title")} action={<Switch label={t("voice.headphones")} checked={headphones} disabled={status !== "idle"} onChange={setHeadphones} />}>
      <div className="flex min-h-[24rem] flex-col gap-3">
        <Notice tone="info" title={t("voice.testMode")} lines={[t("voice.testModeBody")]} />
        <div className="flex items-center gap-3">
          {status === "live" ? (
            <Button variant="danger" onClick={hangUp} icon={<PhoneOff className="size-4" aria-hidden />}>
              {t("voice.hangUp")}
            </Button>
          ) : (
            <Button onClick={() => void start()} disabled={status === "connecting"} icon={<Mic className="size-4" aria-hidden />}>
              {status === "connecting" ? t("voice.connecting") : t("voice.start")}
            </Button>
          )}
          {status === "live" && (
            <div className="flex items-center gap-2 text-xs text-muted" aria-hidden>
              <span>{t("voice.you")}</span>
              <span className="h-2 w-16 overflow-hidden rounded bg-surface-2">
                <span className="block h-full bg-accent" style={{ width: `${Math.min(100, level.mic * 160)}%` }} />
              </span>
              <span>{level.agent ? t("voice.agentSpeaking") : t("voice.listening")}</span>
            </div>
          )}
        </div>
        <Notice tone="bad" lines={error} />
        <div className="flex flex-1 flex-col gap-2 overflow-y-auto" aria-live="polite">
          {lines.length === 0 && status === "idle" && <p className="text-sm text-muted">{t("voice.idle")}</p>}
          {lines.map((line, i) =>
            line.kind === "note" ? (
              <p key={i} className="text-center text-xs text-muted">
                {line.text}
              </p>
            ) : (
              <Bubble
                key={i}
                agent={line.kind === "agent"}
                text={line.text}
                note={
                  [line.latency !== undefined ? `${line.latency} ms` : null, line.interrupted ? t("media.interrupted") : null]
                    .filter(Boolean)
                    .join(" · ") || undefined
                }
              />
            ),
          )}
          <div ref={end} />
        </div>
      </div>
    </Card>
  );
}

/** Talk or type as the caller: the agent answers with its real instructions, model and knowledge. */
export function AgentTestPage() {
  const { t } = useTranslation();
  const { agentId = "" } = useParams();
  const { org } = useAuth();
  const canCall = org ? atLeast(org.role, "manager") : false;
  const agent = useQuery({ queryKey: ["agent", agentId], queryFn: () => getAgent(agentId) });
  const versions = useQuery({ queryKey: ["versions", agentId], queryFn: () => listVersions(agentId) });
  const [choice, setChoice] = useState(DRAFT);
  const [mode, setMode] = useState<"text" | "voice" | "phone">("text");
  const version = useQuery({ queryKey: ["version", agentId, choice], queryFn: () => getVersion(agentId, choice), enabled: choice !== DRAFT });
  const greeting = choice === DRAFT ? agent.data?.config.greeting : version.data?.config.greeting;
  const versionId = choice === DRAFT ? null : choice;

  return (
    <>
      <PageHeader title={agent.data ? t("test.titleFor", { name: agent.data.name }) : t("test.title")} subtitle={t(mode === "phone" ? "test.phoneSubtitle" : "test.subtitle")} />
      {agent.isPending ? (
        <LoadingBlock rows={5} />
      ) : agent.isError ? (
        <ErrorState page error={agent.error} onRetry={() => void agent.refetch()} />
      ) : (
        <div className="flex flex-col gap-5">
          <div className="flex flex-wrap items-end gap-4">
            {mode !== "phone" && (
              <div className="w-64">
                <Field label={t("test.against")}>
                  {(p) => (
                    <Select {...p} value={choice} onChange={(e) => setChoice(e.target.value)}>
                      <option value={DRAFT}>{agent.data.has_unpublished_changes ? t("test.draftUnpublished") : t("test.draft")}</option>
                      {versions.data?.items.map((v) => (
                        <option key={v.id} value={v.id}>
                          {t("test.version", { n: v.version_no })}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
              </div>
            )}
            <SegmentedControl
              label={t("test.mode")}
              value={mode}
              onChange={setMode}
              options={[
                { value: "text", label: t("test.text") },
                { value: "voice", label: t("test.voice") },
                ...(canCall ? [{ value: "phone" as const, label: t("test.phone") }] : []),
              ]}
            />
          </div>
          <p className="-mt-2 text-sm text-muted">{t(`test.uses.${mode}`)}</p>
          {mode === "phone" ? (
            <Card title={t("test.phoneTitle")} className="max-w-2xl">
              <p className="mb-4 text-sm text-muted">
                {t("test.phoneText")}
                {agent.data.has_unpublished_changes && ` ${t("test.phoneDraft")}`}
              </p>
              <PhoneCallPanel agentId={agentId} />
            </Card>
          ) : choice !== DRAFT && version.isPending ? (
            <LoadingBlock rows={5} />
          ) : mode === "voice" ? (
            <VoiceConsole key={`voice-${choice}`} agentId={agentId} versionId={versionId} />
          ) : (
            <TextConsole key={choice} agentId={agentId} greeting={greeting ?? ""} versionId={versionId} />
          )}
        </div>
      )}
    </>
  );
}
