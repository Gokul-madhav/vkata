import { useRef, type KeyboardEvent } from "react";

import { tabId } from "./tabId";

export interface TabItem<K extends string> {
  key: K;
  label: string;
  badge?: string;
}

/** ARIA tabs (roving focus with arrow keys). The caller renders the active panel with
 *  `role="tabpanel"` and `aria-labelledby={tabId(key)}`. */
export function Tabs<K extends string>({
  items,
  active,
  onChange,
  label,
}: {
  items: TabItem<K>[];
  active: K;
  onChange: (key: K) => void;
  label: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(e: KeyboardEvent, index: number) {
    const delta = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!delta) return;
    e.preventDefault();
    const next = (index + delta + items.length) % items.length;
    const item = items[next];
    if (!item) return;
    refs.current[next]?.focus();
    onChange(item.key);
  }

  return (
    <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto border-b border-line">
      {items.map((item, i) => {
        const selected = item.key === active;
        return (
          <button
            key={item.key}
            ref={(el) => {
              refs.current[i] = el;
            }}
            id={tabId(item.key)}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${tabId(item.key)}-panel`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(item.key)}
            onKeyDown={(e) => onKeyDown(e, i)}
            className={`-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium transition ${
              selected ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink"
            }`}
          >
            {item.label}
            {item.badge && (
              <span className="ml-1.5 rounded-full bg-surface-2 px-1.5 py-0.5 text-xs text-muted">{item.badge}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

