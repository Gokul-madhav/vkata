import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Mic, MicOff, Send, Sparkles, Undo2, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { askAssistant, type Proposal } from "../../api/agentBuilder";
import { updateAgent, type Agent, type AgentConfig } from "../../api/agents";
import { ApiError, errorLines } from "../../api/client";
import { Button, Drawer, IconButton, Notice, cn } from "../../components/kit";
import { useDictation } from "../../lib/dictation";
import { changedLines, show } from "./changedLines";
import { speechLang, uiLanguage } from "../home/builderBrief";

type Status = "pending" | "applied" | "discarded" | "undone";

interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  proposal?: Proposal;
  status?: Status;
  error?: string[];
}

const SUGGESTIONS = ["shorterGreeting", "addStep", "collectCity", "formal", "objection"] as const;

function Change({ field, before, after }: { field: string; before: unknown; after: unknown }) {
  const { t } = useTranslation();
  /** Languages by name, not by code. */
  const named = (v: unknown) => (field === "languages" && Array.isArray(v) ? v.map((c) => t(`languages.${String(c)}`, { defaultValue: String(c) })) : v);
  const list = Array.isArray(before) && Array.isArray(after);
  const diff = changedLines(named(before), named(after));
  if (list && diff.removed.length + diff.added.length > 0)
    return (
      <div className="rounded-control border border-line">
        <div className="border-b border-line bg-surface-2 px-3 py-1.5 text-xs font-semibold">{t(`builder.assistant.fields.${field}`, { defaultValue: field })}</div>
        <div className="space-y-2 p-2.5 text-[13px]">
          {diff.removed.length > 0 && (
            <div>
              <div className="mb-1 text-[11px] font-semibold text-muted uppercase">{t("builder.assistant.removed")}</div>
              <p className="whitespace-pre-wrap text-muted line-through decoration-bad/40">{diff.removed.join("\n")}</p>
            </div>
          )}
          {diff.added.length > 0 && (
            <div className="rounded-control bg-ok-bg/40 p-2">
              <div className="mb-1 text-[11px] font-semibold text-ok uppercase">{t("builder.assistant.added")}</div>
              <p className="whitespace-pre-wrap">{diff.added.join("\n")}</p>
            </div>
          )}
          <p className="text-xs text-muted">{t("builder.assistant.restSame")}</p>
        </div>
      </div>
    );
  return (
    <div className="rounded-control border border-line">
      <div className="border-b border-line bg-surface-2 px-3 py-1.5 text-xs font-semibold">
        {t(`builder.assistant.fields.${field}`, { defaultValue: field })}
      </div>
      <div className="grid gap-px bg-line sm:grid-cols-2">
        <div className="bg-surface p-2.5">
          <div className="mb-1 text-[11px] font-semibold text-muted uppercase">{t("builder.assistant.before")}</div>
          <p className="text-[13px] whitespace-pre-wrap text-muted line-through decoration-bad/40">{show(named(before))}</p>
        </div>
        <div className="bg-ok-bg/40 p-2.5">
          <div className="mb-1 text-[11px] font-semibold text-ok uppercase">{t("builder.assistant.after")}</div>
          <p className="text-[13px] whitespace-pre-wrap">{show(named(after))}</p>
        </div>
      </div>
    </div>
  );
}

/** Change the agent by chat: the reply comes with a proposal you apply (saved as the draft) or discard. */
export function AssistantPanel({ agent, dirty, request = "", open, onClose }: { agent: Agent; dirty: boolean; request?: string; open: boolean; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const id = useId();
  const [text, setText] = useState("");
  // A request another tab typed for the owner: they still press Send.
  const [asked, setAsked] = useState("");
  if (open && request !== asked) {
    setAsked(request);
    if (request) setText(request);
  }
  const [messages, setMessages] = useState<Message[]>([]);
  const nextId = useRef(1);
  const end = useRef<HTMLDivElement>(null);
  const dictation = useDictation(speechLang(i18n.language), (s) => setText((x) => (x ? `${x} ${s}` : s)));

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [messages]);

  const patch = (mid: number, p: Partial<Message>) => setMessages((ms) => ms.map((m) => (m.id === mid ? { ...m, ...p } : m)));

  const ask = useMutation({
    mutationFn: (message: string) =>
      askAssistant(agent.id, {
        message,
        history: messages.map((m) => ({ role: m.role, content: m.content })).slice(-12),
        ui_language: uiLanguage(i18n.language),
      }),
    onSuccess: (r) => {
      setMessages((ms) => [
        ...ms,
        { id: nextId.current++, role: "assistant", content: r.reply, proposal: r.proposal ?? undefined, status: r.proposal ? "pending" : undefined },
      ]);
    },
  });

  const save = useMutation({
    mutationFn: ({ name, config, revision }: { mid: number; name: string | null; config: Partial<AgentConfig>; revision: number; next: Status }) =>
      updateAgent(agent.id, { ...(name ? { name } : {}), config, expected_revision: revision }),
    onSuccess: async (updated, v) => {
      patch(v.mid, { status: v.next, error: undefined });
      qc.setQueryData(["agent", agent.id], updated);
      await qc.invalidateQueries({ queryKey: ["agents"] });
    },
    onError: (e, v) => {
      const conflict = e instanceof ApiError && e.code === "draft_conflict";
      patch(v.mid, { error: conflict ? [t("builder.assistant.conflict")] : errorLines(e) });
    },
  });

  const send = (message: string) => {
    const m = message.trim();
    if (!m || ask.isPending) return;
    setMessages((ms) => [...ms, { id: nextId.current++, role: "user", content: m }]);
    setText("");
    ask.mutate(m);
  };

  const apply = (m: Message) => {
    if (!m.proposal) return;
    const { name, config, base_revision } = m.proposal;
    save.mutate({ mid: m.id, name, config, revision: base_revision, next: "applied" });
  };
  const undo = (m: Message) => {
    if (!m.proposal) return;
    const before = m.proposal.before;
    const { name, ...config } = before as { name?: string } & Partial<AgentConfig>;
    save.mutate({ mid: m.id, name: typeof name === "string" ? name : null, config, revision: agent.draft_revision, next: "undone" });
  };

  return (
    <Drawer open={open} onClose={onClose} title={t("builder.assistant.title", { name: agent.name })} width="40rem">
      <div className="-m-5 flex h-[calc(100%+2.5rem)] flex-col">
        <div className="flex-1 space-y-4 overflow-y-auto p-5" aria-live="polite">
          {messages.length === 0 && (
            <div className="rounded-card border border-line bg-surface-2 p-4">
              <p className="flex items-center gap-2 font-semibold">
                <Sparkles className="size-4 text-accent" aria-hidden />
                {t("builder.assistant.intro")}
              </p>
              <p className="mt-1 text-muted">{t("builder.assistant.introBody")}</p>
              <p className="mt-1 text-xs text-muted">{t("builder.usesCredits")}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => send(t(`builder.assistant.suggest.${s}`))}
                    className="rounded-full border border-line bg-surface px-3 py-1.5 text-[13px] hover:border-accent"
                  >
                    {t(`builder.assistant.suggest.${s}`)}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) =>
            m.role === "user" ? (
              <div key={m.id} className="ml-auto max-w-[85%] rounded-card rounded-br-sm bg-accent px-3.5 py-2 text-accent-ink">
                {m.content}
              </div>
            ) : (
              <div key={m.id} className="max-w-[95%] space-y-3">
                <div className="rounded-card rounded-bl-sm border border-line bg-surface-2 px-3.5 py-2 whitespace-pre-wrap">{m.content}</div>
                {m.proposal && (
                  <div className="space-y-2 rounded-card border border-line p-3">
                    <p className="text-xs font-semibold text-muted">{t("builder.assistant.proposed", { count: m.proposal.changed.length })}</p>
                    {m.proposal.changed.map((f) => (
                      <Change
                        key={f}
                        field={f}
                        before={m.proposal?.before[f]}
                        after={f === "name" ? m.proposal?.name : (m.proposal?.config as Record<string, unknown> | undefined)?.[f]}
                      />
                    ))}
                    {m.error && <Notice tone="bad" lines={m.error} />}
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {m.status === "pending" && (
                        <>
                          <Button
                            size="sm"
                            icon={<Check className="size-4" aria-hidden />}
                            disabled={dirty || save.isPending}
                            title={dirty ? t("agent.saveFirst") : undefined}
                            onClick={() => apply(m)}
                          >
                            {t("builder.assistant.apply")}
                          </Button>
                          <Button size="sm" variant="ghost" icon={<X className="size-4" aria-hidden />} onClick={() => patch(m.id, { status: "discarded" })}>
                            {t("builder.assistant.discard")}
                          </Button>
                          {dirty && <span className="text-xs text-warn">{t("builder.assistant.unsaved")}</span>}
                        </>
                      )}
                      {m.status === "applied" && (
                        <>
                          <span className="inline-flex items-center gap-1 text-[13px] font-medium text-ok">
                            <Check className="size-4" aria-hidden />
                            {t("builder.assistant.applied")}
                          </span>
                          <Button size="sm" variant="ghost" icon={<Undo2 className="size-4" aria-hidden />} disabled={save.isPending} onClick={() => undo(m)}>
                            {t("builder.assistant.undo")}
                          </Button>
                        </>
                      )}
                      {m.status === "discarded" && <span className="text-[13px] text-muted">{t("builder.assistant.discarded")}</span>}
                      {m.status === "undone" && <span className="text-[13px] text-muted">{t("builder.assistant.undone")}</span>}
                    </div>
                  </div>
                )}
              </div>
            ),
          )}
          {ask.isPending && <p className="text-muted">{t("builder.assistant.thinking")}</p>}
          {ask.isError && <Notice tone="bad" lines={errorLines(ask.error)} />}
          <div ref={end} />
        </div>
        <form
          className="border-t border-line p-3"
          onSubmit={(e) => {
            e.preventDefault();
            send(text);
          }}
        >
          <label htmlFor={`${id}-msg`} className="sr-only">
            {t("builder.assistant.label")}
          </label>
          <div className="flex items-end gap-2">
            <textarea
              id={`${id}-msg`}
              rows={2}
              value={text}
              maxLength={2000}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send(text);
                }
              }}
              placeholder={t("builder.assistant.placeholder")}
              className="min-h-10 flex-1 resize-none rounded-control border border-line bg-surface px-3 py-2 text-sm outline-none focus:border-accent"
            />
            {dictation.supported && (
              <IconButton
                label={dictation.listening ? t("builder.hero.stopMic") : t("builder.hero.speak")}
                aria-pressed={dictation.listening}
                onClick={dictation.toggle}
                className={cn(dictation.listening && "text-bad")}
              >
                {dictation.listening ? <MicOff className="size-4" aria-hidden /> : <Mic className="size-4" aria-hidden />}
              </IconButton>
            )}
            <Button type="submit" disabled={!text.trim() || ask.isPending} icon={<Send className="size-4" aria-hidden />}>
              {t("builder.assistant.send")}
            </Button>
          </div>
        </form>
      </div>
    </Drawer>
  );
}
