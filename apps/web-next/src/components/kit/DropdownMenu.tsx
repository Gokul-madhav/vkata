import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "./cn";

export interface MenuItem {
  key: string;
  label: ReactNode;
  icon?: ReactNode;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
  /** Shown as a checkbox item (column chooser). */
  checked?: boolean;
}

/** A button that opens a menu. WAI-ARIA menu button: arrows move, Enter/Space choose, Esc
 * closes and returns focus, a click outside closes. Checkbox items stay open on choose. */
export function DropdownMenu({
  label,
  trigger,
  items,
  align = "end",
  triggerClassName,
  className,
}: {
  /** Accessible name of the trigger (and its tooltip when the trigger is an icon). */
  label: string;
  trigger: ReactNode;
  items: MenuItem[];
  align?: "start" | "end";
  triggerClassName?: string;
  /** Classes for the wrapper (e.g. "block w-full" for a full-width trigger). */
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  useEffect(() => {
    if (open) itemRefs.current[active]?.focus();
  }, [open, active]);

  const enabled = items.map((it, i) => (it.disabled ? -1 : i)).filter((i) => i >= 0);
  function move(step: number) {
    const pos = enabled.indexOf(active);
    const next = enabled[(pos + step + enabled.length) % enabled.length];
    if (next !== undefined) setActive(next);
  }
  function onMenuKey(e: KeyboardEvent) {
    if (e.key === "ArrowDown") move(1);
    else if (e.key === "ArrowUp") move(-1);
    else if (e.key === "Home") setActive(enabled[0] ?? 0);
    else if (e.key === "End") setActive(enabled[enabled.length - 1] ?? 0);
    else if (e.key === "Escape" || e.key === "Tab") {
      setOpen(false);
      if (e.key === "Escape") button.current?.focus();
      return;
    } else return;
    e.preventDefault();
  }

  return (
    <div ref={root} className={cn("relative inline-block", className)}>
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={id}
        aria-label={typeof trigger === "string" ? undefined : label}
        title={typeof trigger === "string" ? undefined : label}
        onClick={() => {
          setActive(enabled[0] ?? 0);
          setOpen((o) => !o);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setActive(e.key === "ArrowDown" ? (enabled[0] ?? 0) : (enabled[enabled.length - 1] ?? 0));
            setOpen(true);
          }
        }}
        className={triggerClassName}
      >
        {trigger}
      </button>
      {open && (
        <div
          id={id}
          role="menu"
          aria-label={label}
          onKeyDown={onMenuKey}
          className={cn(
            "absolute z-40 mt-1 min-w-48 rounded-card border border-line bg-surface p-1 shadow-lg",
            align === "end" ? "right-0" : "left-0",
          )}
        >
          {items.map((it, i) => (
            <button
              key={it.key}
              ref={(el) => {
                itemRefs.current[i] = el;
              }}
              type="button"
              role={it.checked === undefined ? "menuitem" : "menuitemcheckbox"}
              aria-checked={it.checked}
              disabled={it.disabled}
              tabIndex={i === active ? 0 : -1}
              onClick={() => {
                it.onSelect();
                if (it.checked === undefined) {
                  setOpen(false);
                  button.current?.focus();
                }
              }}
              className={cn(
                "flex w-full items-center gap-2 rounded-[6px] px-2.5 py-1.5 text-left text-sm hover:bg-surface-2 focus-visible:bg-surface-2 disabled:opacity-50",
                it.danger ? "text-bad" : "text-ink",
              )}
            >
              {it.checked !== undefined && (
                <span
                  aria-hidden
                  className={cn(
                    "grid size-4 place-items-center rounded border text-[10px]",
                    it.checked ? "border-accent bg-accent text-accent-ink" : "border-line",
                  )}
                >
                  {it.checked ? "✓" : ""}
                </span>
              )}
              {it.icon}
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
