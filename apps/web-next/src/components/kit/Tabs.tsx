import { useEffect, useId, useRef, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "./cn";

/** WAI-ARIA tabs: arrow keys move between tabs, Home/End jump to the ends. */
export function Tabs<T extends string>({
  label,
  tabs,
  value,
  onChange,
  children,
}: {
  label: string;
  tabs: { value: T; label: string; icon?: ReactNode }[];
  value: T;
  onChange: (v: T) => void;
  children: ReactNode;
}) {
  const id = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = tabs.findIndex((t) => t.value === value);

  // On a narrow screen the row scrolls sideways: keep the open tab in sight.
  useEffect(() => {
    refs.current[index]?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [index]);

  function onKey(e: KeyboardEvent) {
    const last = tabs.length - 1;
    const next =
      e.key === "ArrowRight" ? (index + 1) % tabs.length
      : e.key === "ArrowLeft" ? (index - 1 + tabs.length) % tabs.length
      : e.key === "Home" ? 0
      : e.key === "End" ? last
      : null;
    if (next === null) return;
    e.preventDefault();
    const tab = tabs[next];
    if (tab) {
      onChange(tab.value);
      refs.current[next]?.focus();
    }
  }

  return (
    <div>
      <div role="tablist" aria-label={label} className="vk-noscroll -mx-1 flex gap-1 overflow-x-auto border-b border-line px-1 lg:flex-wrap lg:overflow-visible" onKeyDown={onKey}>
        {tabs.map((t, i) => {
          const selected = t.value === value;
          return (
            <button
              key={t.value}
              ref={(el) => {
                refs.current[i] = el;
              }}
              role="tab"
              type="button"
              id={`${id}-tab-${t.value}`}
              data-tour={`tab-${t.value}`}
              aria-selected={selected}
              aria-controls={`${id}-panel`}
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(t.value)}
              className={cn(
                "-mb-px inline-flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-sm whitespace-nowrap transition-colors",
                selected ? "border-accent font-semibold text-ink [&_svg]:text-accent" : "border-transparent text-muted hover:text-ink",
              )}
            >
              {t.icon}
              {t.label}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" data-tour="tab-panel" id={`${id}-panel`} aria-labelledby={`${id}-tab-${value}`} className="pt-5">
        {children}
      </div>
    </div>
  );
}
