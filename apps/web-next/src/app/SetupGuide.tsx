import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Check, ChevronDown, Minus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

import { listAgents } from "../api/agents";
import { atLeast } from "../api/auth";
import { listCalls } from "../api/calls";
import { listCampaigns } from "../api/campaigns";
import { listNumbers } from "../api/compliance";
import { listContacts } from "../api/contacts";
import { useAuth } from "../auth/AuthProvider";
import { cn } from "../components/kit";

const STATE_KEY = "vakta-setup-guide";
type View = "bar" | "open" | "small" | "hidden";

function readView(): View {
  try {
    const v = localStorage.getItem(STATE_KEY);
    return v === "open" || v === "small" || v === "hidden" ? v : "bar";
  } catch {
    return "bar";
  }
}

interface Item {
  key: string;
  done: boolean;
  to: string;
}

/** Six first steps, each ticked from real records. */
function useSetupItems(enabled: boolean): Item[] | null {
  const opts = { enabled, staleTime: 60_000 };
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents, ...opts });
  const calls = useQuery({ queryKey: ["setup", "calls"], queryFn: () => listCalls({ page_size: 1 }), ...opts });
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers, ...opts });
  const contacts = useQuery({ queryKey: ["setup", "contacts"], queryFn: () => listContacts(), ...opts });
  const campaigns = useQuery({ queryKey: ["campaigns", "all"], queryFn: listCampaigns, ...opts });
  if (!agents.data) return null;
  const firstAgent = agents.data.items[0];
  const agentTo = firstAgent ? `/agents/${firstAgent.id}` : "/?build=1";
  return [
    { key: "agent", done: agents.data.items.length > 0, to: "/?build=1" },
    { key: "test", done: (calls.data?.total ?? 0) > 0, to: firstAgent ? `${agentTo}/test` : "/?build=1" },
    { key: "publish", done: agents.data.items.some((a) => a.status === "published"), to: agentTo },
    { key: "number", done: (numbers.data ?? []).some((n) => n.status === "active"), to: "/settings/compliance" },
    { key: "contacts", done: (contacts.data?.items.length ?? 0) > 0, to: "/contacts/import" },
    { key: "campaign", done: (campaigns.data?.items ?? []).some((c) => c.status !== "draft"), to: "/campaigns/new" },
  ];
}

function Ring({ done, total, size = 44 }: { done: number; total: number; size?: number }) {
  const r = size / 2 - 4;
  const c = 2 * Math.PI * r;
  return (
    <span className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }} aria-hidden>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgb(255 255 255 / 0.15)" strokeWidth="3.5" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="#a68cff"
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - done / total)}
          className="transition-[stroke-dashoffset] duration-500"
        />
      </svg>
      <span className="absolute text-[12px] font-semibold text-white">
        {done}/{total}
      </span>
    </span>
  );
}

/** Bottom-right helper: what is left before the first real campaign. */
export function SetupGuide() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const allowed = org ? atLeast(org.role, "manager") : false;
  const [view, setViewState] = useState<View>(readView);
  const items = useSetupItems(allowed && view !== "hidden");
  const setView = (v: View) => {
    setViewState(v);
    try {
      localStorage.setItem(STATE_KEY, v);
    } catch {
      // storage blocked
    }
  };
  if (!allowed || view === "hidden" || !items) return null;
  const doneCount = items.filter((i) => i.done).length;
  if (doneCount === items.length) return null;
  const nextIndex = items.findIndex((i) => !i.done);
  const next = items[nextIndex] as Item;
  // The builder questions take the whole page: keep the guide small there.
  const compact = view === "small" || pathname.startsWith("/agents/build");

  if (compact) {
    return (
      <button
        type="button"
        onClick={() => setView("open")}
        aria-label={t("setup.openGuide", { done: doneCount, total: items.length })}
        title={t("setup.title")}
        className="fixed right-5 bottom-5 z-40 grid size-14 place-items-center rounded-full bg-hero-1 shadow-pop ring-1 ring-white/10 transition-transform hover:scale-105"
      >
        <Ring done={doneCount} total={items.length} />
      </button>
    );
  }

  if (view === "open") {
    return (
      <section
        aria-label={t("setup.title")}
        className="vk-rise fixed right-5 bottom-5 z-40 w-[min(360px,calc(100vw-40px))] overflow-hidden rounded-[20px] border border-line bg-surface shadow-pop"
      >
        <header className="vk-hero flex items-center gap-3 px-5 py-4 text-white">
          <Ring done={doneCount} total={items.length} />
          <div className="min-w-0 flex-1">
            <h2 className="font-semibold">{t("setup.title")}</h2>
            <p className="text-[13px] text-white/70">{t("setup.subtitle", { left: items.length - doneCount })}</p>
          </div>
          <button
            type="button"
            onClick={() => setView("bar")}
            aria-label={t("setup.collapse")}
            title={t("setup.collapse")}
            className="grid size-8 place-items-center rounded-full text-white/70 hover:bg-white/10 hover:text-white"
          >
            <ChevronDown className="size-4" aria-hidden />
          </button>
        </header>
        <ol className="flex flex-col p-2">
          {items.map((item, i) => (
            <li key={item.key}>
              <button
                type="button"
                onClick={() => navigate(item.to)}
                className={cn(
                  "flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left transition-colors hover:bg-surface-2",
                  i === nextIndex && "bg-accent-soft hover:bg-accent-soft",
                )}
              >
                <span
                  className={cn(
                    "mt-0.5 grid size-6 shrink-0 place-items-center rounded-full border text-[11px] font-semibold",
                    item.done ? "border-ok bg-ok text-white" : i === nextIndex ? "border-accent text-accent" : "border-line text-muted",
                  )}
                  aria-hidden
                >
                  {item.done ? <Check className="size-3.5" strokeWidth={3} /> : i + 1}
                </span>
                <span className="min-w-0 flex-1">
                  <span className={cn("block text-sm font-medium", item.done && "text-muted line-through")}>
                    {t(`setup.items.${item.key}.title`)}
                  </span>
                  {!item.done && <span className="block text-[13px] text-muted">{t(`setup.items.${item.key}.body`)}</span>}
                  <span className="sr-only">{item.done ? t("wizard.done") : ""}</span>
                </span>
                {i === nextIndex && <ArrowRight className="mt-1 size-4 shrink-0 text-accent" aria-hidden />}
              </button>
            </li>
          ))}
        </ol>
        <footer className="flex justify-end border-t border-line px-4 py-2.5">
          <button type="button" onClick={() => setView("hidden")} className="text-[13px] text-muted hover:text-ink">
            {t("setup.hide")}
          </button>
        </footer>
      </section>
    );
  }

  return (
    <div className="vk-rise fixed right-5 bottom-5 z-40 flex max-w-[calc(100vw-40px)] items-center gap-3 rounded-full bg-hero-1 py-2 pr-2 pl-2 text-white shadow-pop ring-1 ring-white/10">
      <button
        type="button"
        onClick={() => setView("open")}
        className="flex min-w-0 items-center gap-3 rounded-full text-left"
        aria-label={t("setup.openGuide", { done: doneCount, total: items.length })}
      >
        <Ring done={doneCount} total={items.length} />
        <span className="min-w-0">
          <span className="block text-[12px] text-white/60">{t("setup.stepOf", { n: nextIndex + 1, total: items.length })}</span>
          <span className="block truncate text-sm font-semibold">{t(`setup.items.${next.key}.title`)}</span>
        </span>
      </button>
      <button
        type="button"
        onClick={() => navigate(next.to)}
        className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-white px-4 text-sm font-semibold text-[#16151b] hover:bg-white/90"
      >
        {t("setup.doIt")}
        <ArrowRight className="size-4" aria-hidden />
      </button>
      <button
        type="button"
        onClick={() => setView("small")}
        aria-label={t("setup.minimise")}
        title={t("setup.minimise")}
        className="grid size-8 shrink-0 place-items-center rounded-full text-white/60 hover:bg-white/10 hover:text-white"
      >
        <Minus className="size-4" aria-hidden />
      </button>
    </div>
  );
}
