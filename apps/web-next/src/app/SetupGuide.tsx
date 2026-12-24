import { ArrowRight, Check, ChevronDown, Minus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router";

import { atLeast } from "../api/auth";
import { useAuth } from "../auth/AuthProvider";
import { cn } from "../components/kit";
import { useIsPhone } from "../lib/useIsPhone";
import { useSetupItems, type SetupItem } from "./setupItems";

const STATE_KEY = "vakta-setup-guide";
type View = "bar" | "small" | "hidden";

function readView(): View {
  try {
    const v = localStorage.getItem(STATE_KEY);
    return v === "small" || v === "hidden" ? v : "bar";
  } catch {
    return "bar";
  }
}

/** Lists: room for the wide bar. Other pages have forms and buttons it would cover. */
const WIDE_ON = new Set(["/agents", "/campaigns", "/contacts", "/calls", "/followups", "/analytics", "/integrations"]);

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
          stroke="var(--vk-hero-accent)"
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

/** Told at the start: finding out at the end that a mobile number won't do costs weeks. */
export function NumberNote({ className }: { className?: string }) {
  const { t } = useTranslation();
  return (
    <p className={cn("text-[13px] text-muted", className)}>
      {t("setup.numberNote")}{" "}
      <Link to="/contact" className="font-medium text-accent hover:underline">
        {t("setup.numberHelp")}
      </Link>
    </p>
  );
}

/** Bottom-right helper: what is left before the first real campaign. On a phone it is a button in
 * the page header (`slot`), so it never lies on the page. */
export function SetupGuide({ slot }: { slot: HTMLElement | null }) {
  const { t } = useTranslation();
  const { org, me } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const allowed = org ? atLeast(org.role, "manager") && !me?.platform_admin : false;
  const [view, setViewState] = useState<View>(readView);
  const phone = useIsPhone();
  const items = useSetupItems(allowed && view !== "hidden");
  // Open only on the page it was opened on, and only until the person works on that page again.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname;
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => {
      if (!panel.current?.contains(e.target as Node)) setOpenOn(null);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenOn(null);
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("focusin", away);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("focusin", away);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  const setView = (v: View) => {
    setOpenOn(null);
    setViewState(v);
    try {
      localStorage.setItem(STATE_KEY, v);
    } catch {
      // storage blocked
    }
  };
  // Home shows the same steps at the top of the page (pages/home/SetupStrip.tsx).
  if (!allowed || view === "hidden" || pathname === "/" || !items) return null;
  const doneCount = items.filter((i) => i.done).length;
  if (doneCount === items.length) return null;
  const nextIndex = items.findIndex((i) => !i.done);
  const next = items[nextIndex] as SetupItem;
  const go = (to: string) => {
    setOpenOn(null);
    navigate(to);
  };

  if (!open && (phone || view === "small" || !WIDE_ON.has(pathname))) {
    const button = (
      <button
        type="button"
        onClick={() => setOpenOn(pathname)}
        aria-label={t("setup.openGuide", { done: doneCount, total: items.length })}
        title={t("setup.title")}
        className={cn(
          "grid place-items-center rounded-full bg-hero-1",
          phone ? "size-10" : "fixed right-[88px] bottom-5 z-30 size-14 shadow-pop ring-1 ring-white/10 transition-transform hover:scale-105",
        )}
      >
        <Ring done={doneCount} total={items.length} size={phone ? 34 : 44} />
      </button>
    );
    return phone ? slot && createPortal(button, slot) : button;
  }

  if (open) {
    return (
      <section
        ref={panel}
        aria-label={t("setup.title")}
        className="vk-rise fixed right-3 bottom-3 z-30 max-h-[calc(100dvh-84px)] w-[min(360px,calc(100vw-24px))] overflow-x-hidden overflow-y-auto md:right-[88px] md:bottom-5 rounded-[20px] border border-line bg-surface shadow-pop"
      >
        <header className="vk-hero flex items-center gap-3 px-5 py-4 text-white">
          <Ring done={doneCount} total={items.length} />
          <div className="min-w-0 flex-1">
            <h2 className="font-semibold">{t("setup.title")}</h2>
            <p className="text-[13px] text-white/70">{t("setup.subtitle", { left: items.length - doneCount })}</p>
          </div>
          <button
            type="button"
            onClick={() => setOpenOn(null)}
            aria-label={t("setup.collapse")}
            title={t("setup.collapse")}
            className="grid size-8 place-items-center rounded-full text-white/70 hover:bg-white/10 hover:text-white"
          >
            <ChevronDown className="size-4" aria-hidden />
          </button>
        </header>
        {!items.find((i) => i.key === "number")?.done && <NumberNote className="mx-3 mt-3" />}
        <ol className="flex flex-col p-2">
          {items.map((item, i) => (
            <li key={item.key}>
              <button
                type="button"
                onClick={() => go(item.to)}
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
    <div className="vk-rise fixed right-[88px] bottom-5 z-30 flex max-w-[calc(100vw-108px)] items-center gap-3 rounded-full bg-hero-1 py-2 pr-2 pl-2 text-white shadow-pop ring-1 ring-white/10">
      <button
        type="button"
        onClick={() => setOpenOn(pathname)}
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
        onClick={() => go(next.to)}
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
