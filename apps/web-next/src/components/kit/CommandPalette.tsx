import { CornerDownLeft, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "./cn";

export interface Command {
  id: string;
  label: string;
  group: string;
  icon?: ReactNode;
  /** Extra words to match (e.g. English names when the UI is in Telugu). */
  keywords?: string;
  run: () => void;
}

/** ⌘K / Ctrl+K: jump to a page or run an action. A combobox + listbox, fully keyboard driven. */
export function CommandPalette({
  open,
  onClose,
  commands,
}: {
  open: boolean;
  onClose: () => void;
  commands: Command[];
}) {
  const { t } = useTranslation();
  const ref = useRef<HTMLDialogElement>(null);
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) {
      setQ("");
      setActive(0);
      el.showModal();
    }
    if (!open && el.open) el.close();
  }, [open]);

  const matches = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return commands;
    return commands.filter((c) => `${c.label} ${c.keywords ?? ""} ${c.group}`.toLowerCase().includes(needle));
  }, [q, commands]);

  function choose(c: Command | undefined) {
    if (!c) return;
    onClose();
    c.run();
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, matches.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      choose(matches[active]);
    }
  }

  const listId = "command-palette-list";

  return (
    <dialog
      ref={ref}
      aria-label={t("palette.title")}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
      className="mx-auto mt-[12vh] w-[min(36rem,calc(100vw-2rem))] rounded-card border border-line bg-surface p-0 text-ink shadow-2xl backdrop:bg-black/40"
    >
      <div className="flex items-center gap-2.5 border-b border-line px-4">
        <Search className="size-4 text-muted" aria-hidden />
        <input
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={matches[active] ? `cmd-${matches[active].id}` : undefined}
          aria-label={t("palette.placeholder")}
          placeholder={t("palette.placeholder")}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setActive(0);
          }}
          onKeyDown={onKey}
          className="h-12 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted"
        />
      </div>
      <ul id={listId} role="listbox" className="max-h-[50vh] overflow-y-auto p-2">
        {matches.length === 0 && <li className="px-3 py-6 text-center text-sm text-muted">{t("palette.empty", { q })}</li>}
        {matches.map((c, i) => {
          const header = i === 0 || matches[i - 1]?.group !== c.group ? c.group : null;
          return (
            <li key={c.id} role="presentation">
              {header && (
                <div role="presentation" className="px-3 pt-2 pb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">
                  {header}
                </div>
              )}
              <div
                id={`cmd-${c.id}`}
                role="option"
                aria-selected={i === active}
                onMouseEnter={() => setActive(i)}
                onClick={() => choose(c)}
                className={cn(
                  "flex cursor-pointer items-center gap-3 rounded-control px-3 py-2 text-sm",
                  i === active && "bg-accent-soft text-ink",
                )}
              >
                <span className="text-muted">{c.icon}</span>
                <span className="flex-1">{c.label}</span>
                {i === active && <CornerDownLeft className="size-3.5 text-muted" aria-hidden />}
              </div>
            </li>
          );
        })}
      </ul>
      <div className="border-t border-line px-4 py-2 text-xs text-muted">{t("palette.hint")}</div>
    </dialog>
  );
}
