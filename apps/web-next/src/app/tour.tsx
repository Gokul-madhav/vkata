import { ArrowRight } from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import { Button, cn } from "../components/kit";

/** One stop of a guided tour. `target` is the value of a `data-tour="…"` attribute on the page;
 * with no target (or when it isn't on screen) the card shows in the middle. */
export interface TourStep {
  target?: string;
  title: string;
  body: string;
  /** Runs when the step opens (switch a tab, open a group…). */
  onEnter?: () => void;
  /** The last step's main button, e.g. "Describe my first agent". */
  finish?: { label: string; run: () => void };
}

interface TourApi {
  /** Start the tour the current page offers (or the Home tour when it offers none). */
  start: () => void;
  /** True when the current page offers a tour. */
  available: boolean;
}

const Ctx = createContext<{
  register: (id: string, steps: TourStep[]) => () => void;
  open: (id: string) => void;
  api: TourApi;
} | null>(null);

const SEEN_KEY = "vakta-tours-seen";

function readSeen(): string[] {
  try {
    return JSON.parse(localStorage.getItem(SEEN_KEY) ?? "[]") as string[];
  } catch {
    return [];
  }
}

export function markTourSeen(id: string) {
  try {
    const seen = new Set(readSeen());
    seen.add(id);
    localStorage.setItem(SEEN_KEY, JSON.stringify([...seen]));
  } catch {
    // storage blocked: the tour may show again, nothing worse
  }
}

export const tourSeen = (id: string) => readSeen().includes(id);

/** Holds the tours pages register, and draws the one that is running. */
export function TourProvider({ fallback, children }: { fallback: () => void; children: ReactNode }) {
  const [tours, setTours] = useState<Record<string, TourStep[]>>({});
  const [order, setOrder] = useState<string[]>([]);
  const [running, setRunning] = useState<string | null>(null);

  const register = useCallback((id: string, steps: TourStep[]) => {
    setTours((t) => ({ ...t, [id]: steps }));
    setOrder((o) => [...o.filter((x) => x !== id), id]);
    return () => {
      setTours(({ [id]: _gone, ...rest }) => rest);
      setOrder((o) => o.filter((x) => x !== id));
      setRunning((r) => (r === id ? null : r));
    };
  }, []);

  const current = order[order.length - 1] ?? null;
  const api = useMemo<TourApi>(
    () => ({ start: () => (current ? setRunning(current) : fallback()), available: current !== null }),
    [current, fallback],
  );
  const value = useMemo(() => ({ register, open: setRunning, api }), [register, api]);
  const steps = running ? tours[running] : undefined;

  return (
    <Ctx.Provider value={value}>
      {children}
      {running && steps && steps.length > 0 && (
        <TourOverlay
          key={running}
          steps={steps}
          onClose={() => {
            markTourSeen(running);
            setRunning(null);
          }}
        />
      )}
    </Ctx.Provider>
  );
}

export function useTourApi(): TourApi {
  const c = useContext(Ctx);
  return c?.api ?? { start: () => undefined, available: false };
}

/** A page offers a tour while it is shown. `autoStart` opens it once, the first time. */
export function usePageTour(id: string, steps: TourStep[], autoStart = false) {
  const c = useContext(Ctx);
  const register = c?.register;
  const open = c?.open;
  useEffect(() => (register ? register(id, steps) : undefined), [register, id, steps]);
  useEffect(() => {
    if (autoStart && open && !tourSeen(id)) {
      const t = window.setTimeout(() => open(id), 400);
      return () => window.clearTimeout(t);
    }
  }, [autoStart, open, id]);
  return useCallback(() => open?.(id), [open, id]);
}

interface Box {
  top: number;
  left: number;
  width: number;
  height: number;
}

const PAD = 6;
const GAP = 16;
const CARD_W = 380;

function sameBox(a: Box | null, b: Box | null) {
  return a === b || (!!a && !!b && a.top === b.top && a.left === b.left && a.width === b.width && a.height === b.height);
}

/** Where the card goes: beside the target if it fits, else below, above, or the corner. */
function place(target: Box | null, card: { w: number; h: number }) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const clampX = (x: number) => Math.max(12, Math.min(x, vw - card.w - 12));
  const clampY = (y: number) => Math.max(12, Math.min(y, vh - card.h - 12));
  if (!target) return { left: (vw - card.w) / 2, top: Math.max(12, (vh - card.h) / 2) };
  const right = target.left + target.width + GAP;
  if (right + card.w < vw - 12 && target.width < vw * 0.45) return { left: right, top: clampY(target.top) };
  const below = target.top + target.height + GAP;
  if (below + card.h < vh - 12) return { left: clampX(target.left + target.width / 2 - card.w / 2), top: below };
  const above = target.top - GAP - card.h;
  if (above > 12) return { left: clampX(target.left + target.width / 2 - card.w / 2), top: above };
  const left = target.left - GAP - card.w;
  if (left > 12) return { left, top: clampY(target.top) };
  return { left: vw - card.w - 20, top: vh - card.h - 20 };
}

function TourOverlay({ steps, onClose }: { steps: TourStep[]; onClose: () => void }) {
  const { t } = useTranslation();
  const [index, setIndex] = useState(0);
  const step = steps[Math.min(index, steps.length - 1)] as TourStep;
  const last = index === steps.length - 1;
  const [box, setBox] = useState<Box | null>(null);
  const [cardSize, setCardSize] = useState({ w: CARD_W, h: 220 });
  const card = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    step.onEnter?.();
  }, [step]);

  // Follow the target while it moves (tab switches, scrolling, layout settling).
  useLayoutEffect(() => {
    let frame = 0;
    let scrolled = false;
    const tick = () => {
      const el = step.target ? document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`) : null;
      let next: Box | null = null;
      if (el) {
        if (!scrolled) {
          el.scrollIntoView({ block: "nearest", behavior: "smooth" });
          scrolled = true;
        }
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          next = {
            top: Math.round(r.top - PAD),
            left: Math.round(r.left - PAD),
            width: Math.round(r.width + PAD * 2),
            height: Math.round(Math.min(r.height + PAD * 2, window.innerHeight - 24)),
          };
        }
      }
      setBox((b) => (sameBox(b, next) ? b : next));
      if (card.current) {
        const w = card.current.offsetWidth;
        const h = card.current.offsetHeight;
        setCardSize((s) => (s.w === w && s.h === h ? s : { w, h }));
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [step]);

  useEffect(() => {
    card.current?.focus();
  }, [index]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight" && !last) setIndex((i) => i + 1);
      else if (e.key === "ArrowLeft" && index > 0) setIndex((i) => i - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, last, onClose]);

  const pos = place(box, cardSize);

  return createPortal(
    <div className="fixed inset-0 z-[70]">
      {/* Blocks clicks on the page; dims it when there is no spotlight. */}
      <div className={cn("absolute inset-0", !box && "bg-[rgb(18_14_30/0.48)]")} />
      {box && (
        <div
          aria-hidden
          className="vk-spot pointer-events-none absolute rounded-[16px] ring-4 ring-white/70 dark:ring-white/15"
          style={box}
        />
      )}
      <div
        ref={card}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        aria-describedby={`${id}-body`}
        tabIndex={-1}
        key={index}
        className="vk-rise absolute rounded-[20px] border border-line bg-surface p-6 shadow-pop outline-none"
        style={{ width: Math.min(CARD_W, window.innerWidth - 24), ...pos }}
      >
        <div className="flex items-center gap-2 text-[13px] text-muted">
          <span>{t("tour.count", { n: index + 1, total: steps.length })}</span>
          <span className="ml-auto flex items-center gap-1" aria-hidden>
            {steps.map((_, i) => (
              <span
                key={i}
                className={cn("h-1 rounded-full transition-all", i === index ? "w-5 bg-accent" : "w-1 bg-line")}
              />
            ))}
          </span>
        </div>
        <h2 id={`${id}-title`} className="mt-3 text-lg font-semibold">
          {step.title}
        </h2>
        <p id={`${id}-body`} className="mt-1.5 text-[15px] leading-relaxed text-muted">
          {step.body}
        </p>
        <div className="mt-5 flex items-center gap-2">
          {last && step.finish ? (
            <Button
              variant="dark"
              size="lg"
              icon={<ArrowRight className="size-4" aria-hidden />}
              className="flex-row-reverse"
              onClick={() => {
                onClose();
                step.finish?.run();
              }}
            >
              {step.finish.label}
            </Button>
          ) : (
            <Button
              variant="dark"
              size="lg"
              icon={<ArrowRight className="size-4" aria-hidden />}
              className="flex-row-reverse"
              onClick={() => (last ? onClose() : setIndex(index + 1))}
            >
              {last ? t("tour.done") : t("common.next")}
            </Button>
          )}
          {index > 0 && (
            <Button variant="ghost" size="lg" onClick={() => setIndex(index - 1)}>
              {t("common.back")}
            </Button>
          )}
          {!last && (
            <button type="button" onClick={onClose} className="ml-auto text-sm text-muted hover:text-ink">
              {t("tour.skip")}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
