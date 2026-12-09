import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useParams } from "react-router";

import {
  getAgent,
  getVersion,
  listVersions,
  testChat,
  type ChatMessage,
  type TestChatResponse,
} from "../../api/agents";
import { errorLines } from "../../api/client";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { PageHeader, Panel } from "../../components/ui/Page";
import { Button } from "../../components/ui/Button";
import { Card, Skeleton } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { VoiceConsole } from "./VoiceConsole";

const DRAFT = "draft";

function Retrieved({ result }: { result: TestChatResponse | null }) {
  if (!result) {
    return <p className="text-sm text-muted">Send a message to see which knowledge the agent was given.</p>;
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        {result.model} · {result.latency_ms} ms · {result.usage.input_tokens} in / {result.usage.output_tokens} out tokens
        {result.usage.cache_read_tokens > 0 && ` · ${result.usage.cache_read_tokens} cached`}
      </p>
      {result.retrieval_error && <Alert tone="warn" title="Knowledge search failed">{result.retrieval_error}</Alert>}
      {result.retrieved.length === 0 && !result.retrieval_error && (
        <p className="text-sm text-muted">No knowledge matched this message.</p>
      )}
      <ol className="flex flex-col gap-2">
        {result.retrieved.map((c) => (
          <li key={c.chunk_id} className={`rounded-lg border px-3 py-2 text-sm ${c.used ? "border-accent/40 bg-surface-2" : "border-line opacity-70"}`}>
            <p className="mb-1 text-xs text-muted">
              {c.document_title} · part {c.seq + 1} · match {c.score.toFixed(2)} · {c.used ? "given to the AI" : "below threshold, not used"}
            </p>
            <p className="line-clamp-6 whitespace-pre-line">{c.content}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Console({ agentId, greeting, versionId }: { agentId: string; greeting: string; versionId: string | null }) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [last, setLast] = useState<TestChatResponse | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const send = useMutation({
    mutationFn: (history: ChatMessage[]) => testChat(agentId, history, versionId),
    onSuccess: (result, history) => {
      setLast(result);
      setMessages([...history, { role: "assistant", content: result.reply || "(no reply)" }]);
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
    <div className="grid gap-5 lg:grid-cols-[3fr_2fr]">
      <Card className="flex min-h-[28rem] flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Conversation</h2>
          <Button className="px-2.5 py-1 text-xs" onClick={() => { setMessages([]); setLast(null); send.reset(); }}>
            Start over
          </Button>
        </div>
        <div className="flex flex-1 flex-col gap-2 overflow-y-auto" aria-live="polite">
          {greeting && <Bubble role="assistant" text={greeting} note="greeting" />}
          {messages.map((m, i) => (
            <Bubble key={i} role={m.role} text={m.content} />
          ))}
          {send.isPending && <p className="text-xs text-muted">The agent is replying…</p>}
          <div ref={end} />
        </div>
        {send.isError && <ErrorAlert lines={errorLines(send.error)} />}
        <form onSubmit={submit} className="flex gap-2">
          <input aria-label="Your message" className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm"
            placeholder="Type what a caller would say…" value={input} maxLength={2000} onChange={(e) => setInput(e.target.value)} />
          <Button type="submit" variant="primary" disabled={!input.trim() || send.isPending || messages.length >= 39}>
            Send
          </Button>
        </form>
      </Card>
      <Panel title="Knowledge used for the last reply">
        <Retrieved result={last} />
      </Panel>
    </div>
  );
}

function Bubble({ role, text, note }: { role: ChatMessage["role"]; text: string; note?: string }) {
  const agent = role === "assistant";
  return (
    <div className={`flex ${agent ? "justify-start" : "justify-end"}`}>
      <div className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm ${agent ? "bg-surface-2" : "bg-accent text-accent-ink"}`}>
        <span className="sr-only">{agent ? "Agent: " : "You: "}</span>
        {text}
        {note && <span className="ml-2 text-xs text-muted">({note})</span>}
      </div>
    </div>
  );
}

export function AgentTestPage() {
  const { agentId = "" } = useParams();
  const agent = useQuery({ queryKey: ["agent", agentId], queryFn: () => getAgent(agentId) });
  const versions = useQuery({ queryKey: ["versions", agentId], queryFn: () => listVersions(agentId) });
  const [choice, setChoice] = useState(DRAFT);
  const [mode, setMode] = useState<"text" | "voice">("text");
  const version = useQuery({
    queryKey: ["version", agentId, choice],
    queryFn: () => getVersion(agentId, choice),
    enabled: choice !== DRAFT,
  });
  const greeting = choice === DRAFT ? agent.data?.config.greeting : version.data?.config.greeting;

  return (
    <section aria-labelledby="test-title" className="flex flex-col gap-4">
      <PageHeader
        id="test-title"
        back={{ to: `/agents/${agentId}`, label: "Back to the agent" }}
        title={`Test console${agent.data ? `: ${agent.data.name}` : ""}`}
        description="Talk or type as if you were the caller. The agent answers with its real instructions, model and knowledge. Nothing is saved."
      />
      {agent.isPending ? (
        <Skeleton className="h-64" />
      ) : agent.isError ? (
        <ErrorAlert lines={errorLines(agent.error)} />
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-4">
          <div className="w-64">
            <SelectField label="Test against" value={choice} onChange={(e) => setChoice(e.target.value)}>
              <option value={DRAFT}>Current draft{agent.data.has_unpublished_changes ? " (unpublished)" : ""}</option>
              {versions.data?.items.map((v) => (
                <option key={v.id} value={v.id}>
                  Version {v.version_no}
                </option>
              ))}
            </SelectField>
          </div>
          <div role="radiogroup" aria-label="Test mode" className="flex gap-1 rounded-lg border border-line p-1">
            {(["text", "voice"] as const).map((m) => (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={mode === m}
                onClick={() => setMode(m)}
                className={`rounded-md px-3 py-1.5 text-sm ${mode === m ? "bg-surface-2 font-medium" : "text-muted"}`}
              >
                {m === "text" ? "Text" : "Voice"}
              </button>
            ))}
          </div>
          </div>
          {choice !== DRAFT && version.isPending ? (
            <Skeleton className="h-64" />
          ) : mode === "voice" ? (
            <VoiceConsole key={`voice-${choice}`} agentId={agentId} versionId={choice === DRAFT ? null : choice} />
          ) : (
            <Console key={choice} agentId={agentId} greeting={greeting ?? ""} versionId={choice === DRAFT ? null : choice} />
          )}
        </>
      )}
    </section>
  );
}
