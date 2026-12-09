import { CheckCircle2, AlertTriangle, X } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

import { cn } from "./cn";

type ToastKind = "ok" | "bad";
interface ToastItem {
  id: number;
  kind: ToastKind;
  text: string;
}

const ToastContext = createContext<((text: string, kind?: ToastKind) => void) | null>(null);

let nextId = 1;

/** Short confirmations in the bottom corner, read out by screen readers (aria-live). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const show = useCallback(
    (text: string, kind: ToastKind = "ok") => {
      const id = nextId++;
      setItems((xs) => [...xs.slice(-2), { id, kind, text }]);
      setTimeout(() => dismiss(id), kind === "bad" ? 8000 : 4000);
    },
    [dismiss],
  );
  const value = useMemo(() => show, [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div aria-live="polite" className="fixed right-4 bottom-4 z-50 flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2">
        {items.map((x) => (
          <div
            key={x.id}
            role={x.kind === "bad" ? "alert" : "status"}
            className={cn(
              "flex items-start gap-2.5 rounded-card border border-line bg-surface px-4 py-3 text-sm shadow-lg",
            )}
          >
            {x.kind === "ok" ? (
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden />
            ) : (
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-bad" aria-hidden />
            )}
            <span className="flex-1">{x.text}</span>
            <button type="button" aria-label="Dismiss" onClick={() => dismiss(x.id)} className="text-muted hover:text-ink">
              <X className="size-4" aria-hidden />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast(): (text: string, kind?: ToastKind) => void {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used inside <ToastProvider>");
  return ctx;
}
