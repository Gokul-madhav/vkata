/** The in-app assistant: a chat bubble in the corner on every page. It answers questions about
 * the app and the account (it looks things up with read-only tools on the api), opens pages
 * when asked, and offers buttons for changes, which run only when the user clicks them. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUp, Check, Loader2, MessageCircle, RotateCcw, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

import { publishAgent } from "../api/agents";
import { askAssistant, type ChatAction, type ChatTurn } from "../api/assistant";
import { campaignAction } from "../api/campaigns";
import { errorLines } from "../api/client";
import { setInstantLive } from "../api/instant";
import { useAuth } from "../auth/AuthProvider";
import { cn } from "../components/kit";
import { firstName } from "../lib/names";
import { useIsPhone } from "../lib/useIsPhone";

const STORE = "vakta-assistant";
const MAX_SENT = 20; // turns sent back to the api

interface Msg extends ChatTurn {
  actions?: ChatAction[];
  error?: boolean;
}

function load(key: string): Msg[] {
  try {
    const raw = sessionStorage.getItem(key);
    const v: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(v) ? (v as Msg[]).slice(-40) : [];
  } catch {
    return [];
  }
}

/** Light formatting for replies: paragraphs, "- " / "1. " lists and **bold**. */
function Rich({ text }: { text: string }) {
  const bold = (s: string): ReactNode[] =>
    s.split(/(\*\*[^*]+\*\*)/g).map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong> : p));
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (!list) return;
    const Tag = list.ordered ? "ol" : "ul";
    blocks.push(
      <Tag key={blocks.length} className={cn("my-1 space-y-1 pl-5", list.ordered ? "list-decimal" : "list-disc")}>
        {list.items.map((it, i) => (
          <li key={i}>{bold(it)}</li>
        ))}
      </Tag>,
    );
    list = null;
  };
  for (const line of text.split("\n")) {
    const m = /^\s*(?:([-*•])|(\d+)[.)])\s+(.*)$/.exec(line);
    if (m) {
      const ordered = Boolean(m[2]);
      if (!list || list.ordered !== ordered) {
        flush();
        list = { ordered, items: [] };
      }
      list.items.push(m[3] ?? "");
    } else {
      flush();
      if (line.trim()) blocks.push(<p key={blocks.length}>{bold(line)}</p>);
    }
  }
  flush();
  return <div className="space-y-2">{blocks}</div>;
}

function ConfirmButton({ action }: { action: ChatAction }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const run = useMutation({
    mutationFn: async () => {
      const id = action.id ?? "";
      if (action.action === "publish_agent") await publishAgent(id, t("assistant.publishNote"));
      else if (action.action === "take_leads_on" || action.action === "take_leads_off")
        await setInstantLive(id, action.action === "take_leads_on");
      else if (action.action === "pause_campaign" || action.action === "resume_campaign")
        await campaignAction(id, action.action === "pause_campaign" ? "pause" : "resume");
    },
    onSuccess: () => void qc.invalidateQueries(),
  });
  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        disabled={run.isPending || run.isSuccess}
        onClick={() => run.mutate()}
        className={cn(
          "inline-flex items-center gap-2 self-start rounded-full px-3.5 py-1.5 text-[13px] font-semibold transition",
          run.isSuccess ? "bg-ok/15 text-ok" : "bg-accent text-accent-ink hover:brightness-110 disabled:opacity-60",
        )}
      >
        {run.isPending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : run.isSuccess ? <Check className="size-3.5" aria-hidden /> : null}
        {run.isSuccess ? t("assistant.done") : action.label}
      </button>
      {run.isError && <span className="text-xs text-bad">{errorLines(run.error).join(" ")}</span>}
    </div>
  );
}

/** `slot`: where the button sits on a phone (the page header), so it never lies on the page. */
export function Assistant({ slot }: { slot: HTMLElement | null }) {
  const phone = useIsPhone();
  const { t } = useTranslation();
  const { me, org } = useAuth();
  // One conversation per person and organization, so a different sign-in never sees it.
  const store = `${STORE}:${me?.user.id ?? "-"}:${org?.organization_id ?? "-"}`;
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>(() => load(store));
  const [loadedFor, setLoadedFor] = useState(store);
  if (loadedFor !== store) {
    setLoadedFor(store);
    setMsgs(load(store));
  }
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    try {
      sessionStorage.setItem(store, JSON.stringify(msgs.slice(-40)));
    } catch {
      // storage blocked
    }
  }, [msgs, store]);
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [msgs, open]);
  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const ask = useMutation({
    mutationFn: (history: Msg[]) =>
      askAssistant(
        history.filter((m) => !m.error).slice(-MAX_SENT).map(({ role, content }) => ({ role, content })),
        pathname + search,
      ),
    onSuccess: (r) => {
      setMsgs((m) => [...m, { role: "assistant", content: r.reply, actions: r.actions }]);
      const go = r.actions.find((a) => a.type === "navigate" && a.to);
      if (go?.to) navigate(go.to); // asked to go somewhere: go there
    },
    onError: (e) => setMsgs((m) => [...m, { role: "assistant", content: errorLines(e).join(" "), error: true }]),
  });

  const send = (text: string) => {
    const q = text.trim();
    if (!q || ask.isPending) return;
    const next: Msg[] = [...msgs, { role: "user", content: q.slice(0, 4000) }];
    setMsgs(next);
    setDraft("");
    ask.mutate(next);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(draft);
    }
  };
  const first = firstName(me?.user.full_name);
  const starters = [t("assistant.s1"), t("assistant.s2"), t("assistant.s3"), t("assistant.s4")];

  const button = (
      <button
        type="button"
        aria-label={open ? t("assistant.close") : t("assistant.open")}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "grid place-items-center rounded-full bg-gradient-to-br from-[var(--vk-head-1)] to-[var(--vk-head-2)] text-white",
          phone ? "relative size-10" : "fixed right-5 bottom-5 z-50 size-14 shadow-pop ring-4 ring-accent/15 transition-transform hover:scale-105",
        )}
      >
        {open ? <X className={phone ? "size-5" : "size-6"} aria-hidden /> : <MessageCircle className={phone ? "size-5" : "size-6"} aria-hidden />}
        {!open && msgs.length === 0 && <span aria-hidden className="absolute -top-0.5 -right-0.5 size-3.5 rounded-full border-2 border-surface bg-ok" />}
      </button>
  );

  return (
    <>
      {phone ? slot && createPortal(button, slot) : button}

      {open && (
        <section
          role="dialog"
          aria-label={t("assistant.title")}
          className="vk-rise fixed right-3 bottom-3 z-50 flex h-[min(640px,calc(100dvh-84px))] w-[min(410px,calc(100vw-24px))] md:right-5 md:bottom-24 md:h-[min(640px,calc(100vh-120px))] flex-col overflow-hidden rounded-[22px] border border-line bg-surface shadow-pop"
        >
          <header className="relative flex items-center gap-3 overflow-hidden bg-gradient-to-br from-[var(--vk-head-1)] to-[var(--vk-head-2)] px-4 py-3.5 text-white">
            <span aria-hidden className="absolute -top-16 -right-10 size-40 rounded-full border border-white/15" />
            <span className="grid size-9 place-items-center rounded-xl bg-white/15">
              <Sparkles className="size-5" aria-hidden />
            </span>
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{t("assistant.title")}</p>
              <p className="text-xs text-white/75">{t("assistant.subtitle")}</p>
            </div>
            {msgs.length > 0 && (
              <button
                type="button"
                title={t("assistant.newChat")}
                aria-label={t("assistant.newChat")}
                onClick={() => setMsgs([])}
                className="relative grid size-8 place-items-center rounded-full hover:bg-white/15"
              >
                <RotateCcw className="size-4" aria-hidden />
              </button>
            )}
            <button
              type="button"
              aria-label={t("assistant.close")}
              onClick={() => setOpen(false)}
              className="relative grid size-8 place-items-center rounded-full hover:bg-white/15"
            >
              <X className="size-4" aria-hidden />
            </button>
          </header>

          <div ref={listRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-4" aria-live="polite">
            {msgs.length === 0 && (
              <div className="flex flex-col gap-3">
                <div className="rounded-2xl rounded-tl-md bg-surface-2 px-3.5 py-2.5 text-sm">
                  <p className="font-semibold">{first ? t("assistant.helloName", { name: first }) : t("assistant.hello")}</p>
                  <p className="mt-1 text-muted">{t("assistant.intro")}</p>
                </div>
                <div className="flex flex-col gap-2">
                  {starters.map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => send(s)}
                      className="group flex items-center justify-between gap-2 rounded-xl border border-line px-3.5 py-2.5 text-left text-sm hover:border-accent/50 hover:bg-accent-soft"
                    >
                      {s}
                      <ArrowRight className="size-4 shrink-0 text-muted transition group-hover:translate-x-0.5 group-hover:text-accent" aria-hidden />
                    </button>
                  ))}
                </div>
              </div>
            )}
            {msgs.map((m, i) =>
              m.role === "user" ? (
                <div key={i} className="ml-10 rounded-2xl rounded-tr-md bg-accent px-3.5 py-2.5 text-sm whitespace-pre-wrap text-accent-ink">
                  {m.content}
                </div>
              ) : (
                <div key={i} className="mr-6 flex flex-col gap-2">
                  <div className={cn("rounded-2xl rounded-tl-md px-3.5 py-2.5 text-sm", m.error ? "bg-bad/10 text-bad" : "bg-surface-2")}>
                    <Rich text={m.content} />
                  </div>
                  {m.actions?.map((a, j) =>
                    a.type === "navigate" && a.to ? (
                      <button
                        key={j}
                        type="button"
                        onClick={() => navigate(a.to ?? "/")}
                        className="inline-flex items-center gap-1.5 self-start rounded-full border border-accent/40 px-3 py-1 text-[13px] font-medium text-accent hover:bg-accent-soft"
                      >
                        {t("assistant.goTo", { page: a.label })}
                        <ArrowRight className="size-3.5" aria-hidden />
                      </button>
                    ) : a.type === "confirm" ? (
                      <ConfirmButton key={j} action={a} />
                    ) : null,
                  )}
                </div>
              ),
            )}
            {ask.isPending && (
              <div className="mr-6 inline-flex items-center gap-1.5 rounded-2xl rounded-tl-md bg-surface-2 px-4 py-3" aria-label={t("assistant.thinking")}>
                {[0, 1, 2].map((d) => (
                  <span key={d} className="size-1.5 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d * 120}ms` }} />
                ))}
              </div>
            )}
          </div>

          <div className="border-t border-line p-3">
            <div className="flex items-end gap-2 rounded-2xl border border-line bg-surface-2 px-3 py-2 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
              <textarea
                ref={inputRef}
                rows={1}
                value={draft}
                maxLength={4000}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={onKeyDown}
                placeholder={t("assistant.placeholder")}
                aria-label={t("assistant.placeholder")}
                className="max-h-32 min-h-[24px] flex-1 resize-none bg-transparent text-sm outline-none placeholder:text-muted"
              />
              <button
                type="button"
                aria-label={t("assistant.send")}
                disabled={!draft.trim() || ask.isPending}
                onClick={() => send(draft)}
                className="grid size-8 shrink-0 place-items-center rounded-full bg-accent text-accent-ink transition disabled:opacity-40"
              >
                <ArrowUp className="size-4" aria-hidden />
              </button>
            </div>
            <p className="mt-1.5 text-center text-[11px] text-muted">{t("assistant.footnote")}</p>
          </div>
        </section>
      )}
    </>
  );
}
