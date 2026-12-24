import { Check, ChevronDown, Search } from "lucide-react";
import {
  Children,
  Fragment,
  isValidElement,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type ReactElement,
  type ReactNode,
  type SelectHTMLAttributes,
} from "react";
import { useTranslation } from "react-i18next";

import { cn } from "./cn";

interface Opt {
  value: string;
  label: ReactNode;
  text: string;
  disabled: boolean;
}

function textOf(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children);
  return "";
}

/** Reads the <option> children (also inside fragments and arrays), the same markup a native select takes. */
function readOptions(children: ReactNode): Opt[] {
  const out: Opt[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child)) return;
    const el = child as ReactElement<{ value?: string | number; children?: ReactNode; disabled?: boolean }>;
    if (el.type === Fragment) out.push(...readOptions(el.props.children));
    else if (el.type === "option") {
      const text = textOf(el.props.children);
      out.push({ value: String(el.props.value ?? text), label: el.props.children, text, disabled: Boolean(el.props.disabled) });
    }
  });
  return out;
}

const SEARCH_AFTER = 8;

type SelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "defaultValue"> & {
  value?: string | number;
  defaultValue?: string | number;
  /** A filter that is set: shown tinted, so set filters stand out from "Any". */
  active?: boolean;
};

/** A dropdown with our own look (the browser's plain option list is replaced by a styled panel).
 * Takes the same <option> children and `onChange(e => e.target.value)` as a native select, so
 * pages did not change. WAI-ARIA select-only combobox: arrows move, Enter/Space choose, letters
 * jump, Esc closes. Long lists get a search box. The panel opens in the top layer (popover), so
 * it shows above dialogs and is never cut off by a card. */
export function Select({
  className,
  children,
  active,
  value,
  defaultValue,
  onChange,
  disabled,
  required,
  name,
  id: idProp,
  ...rest
}: SelectProps) {
  const { t } = useTranslation();
  const auto = useId();
  const id = idProp ?? auto;
  const listId = `${id}-list`;
  const options = readOptions(children);
  const [inner, setInner] = useState(String(defaultValue ?? options[0]?.value ?? ""));
  const current = value !== undefined ? String(value) : inner;
  const selected = options.find((o) => o.value === current);
  const [open, setOpen] = useState(false);
  const [activeIdx, setActiveIdx] = useState(0);
  const [query, setQuery] = useState("");
  const [place, setPlace] = useState<{ top: number; left: number; width: number; up: boolean; maxH: number } | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const searchBox = useRef<HTMLInputElement>(null);
  const typed = useRef({ text: "", at: 0 });
  const searchable = options.length > SEARCH_AFTER;
  const q = query.trim().toLowerCase();
  const shown = q ? options.filter((o) => o.text.toLowerCase().includes(q) || o.value.toLowerCase().includes(q)) : options;

  function place_() {
    const r = button.current?.getBoundingClientRect();
    if (!r) return;
    const below = window.innerHeight - r.bottom - 8;
    const above = r.top - 8;
    const up = below < 240 && above > below;
    setPlace({ top: up ? r.top - 4 : r.bottom + 4, left: r.left, width: r.width, up, maxH: Math.min(320, Math.max(160, up ? above : below)) });
  }

  // A panel wider than its button must not run off the right edge of the screen.
  useLayoutEffect(() => {
    const el = panel.current;
    if (!open || !el || !place) return;
    const over = place.left + el.offsetWidth + 8 - window.innerWidth;
    if (over > 0 && place.left > 8) setPlace({ ...place, left: Math.max(8, place.left - over) });
  }, [open, place]);

  function openList() {
    if (disabled) return;
    setQuery("");
    setActiveIdx(Math.max(0, options.findIndex((o) => o.value === current)));
    place_();
    setOpen(true);
  }
  function close(focus = true) {
    setOpen(false);
    if (focus) button.current?.focus();
  }
  function choose(o: Opt | undefined) {
    if (!o || o.disabled) return;
    if (value === undefined) setInner(o.value);
    if (o.value !== current) {
      const target = { value: o.value, name: name ?? "" };
      onChange?.({ target, currentTarget: target } as unknown as ChangeEvent<HTMLSelectElement>);
    }
    close();
  }

  // Top layer: above modal dialogs and outside any overflow clipping.
  useLayoutEffect(() => {
    const el = panel.current as (HTMLDivElement & { showPopover?: () => void; hidePopover?: () => void }) | null;
    if (!open || !el?.showPopover) return;
    try {
      el.showPopover();
    } catch {
      /* already shown */
    }
    return () => {
      try {
        el.hidePopover?.();
      } catch {
        /* already hidden */
      }
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    if (searchable) searchBox.current?.focus();
    const away = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) close(false);
    };
    const move = () => place_();
    document.addEventListener("mousedown", away);
    window.addEventListener("resize", move);
    window.addEventListener("scroll", move, true);
    return () => {
      document.removeEventListener("mousedown", away);
      window.removeEventListener("resize", move);
      window.removeEventListener("scroll", move, true);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (open) panel.current?.querySelector(`[data-idx="${activeIdx}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [open, activeIdx]);

  function step(from: number, by: number) {
    for (let i = 1; i <= shown.length; i++) {
      const n = (from + by * i + shown.length * i) % shown.length;
      if (!shown[n]?.disabled) return n;
    }
    return from;
  }

  function onKey(e: KeyboardEvent) {
    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) {
        e.preventDefault();
        openList();
      } else if (e.key.length === 1 && /\S/.test(e.key)) jump(e.key, false);
      return;
    }
    if (e.key === "ArrowDown") setActiveIdx((a) => step(a, 1));
    else if (e.key === "ArrowUp") setActiveIdx((a) => step(a, -1));
    else if (e.key === "Home") setActiveIdx(step(-1, 1));
    else if (e.key === "End") setActiveIdx(step(shown.length, -1));
    else if (e.key === "Enter" || (e.key === " " && !searchable)) choose(shown[activeIdx]);
    else if (e.key === "Escape") {
      e.stopPropagation(); // close the list, not the dialog around it
      close();
    } else if (e.key === "Tab") {
      close(false);
      return;
    } else {
      if (!searchable && e.key.length === 1) jump(e.key, true);
      return;
    }
    e.preventDefault();
  }

  /** Type a letter (or a few quickly) to jump to the option that starts with them. */
  function jump(key: string, listOpen: boolean) {
    const now = Date.now();
    typed.current = { text: (now - typed.current.at < 700 ? typed.current.text : "") + key.toLowerCase(), at: now };
    const hit = options.findIndex((o) => !o.disabled && o.text.toLowerCase().startsWith(typed.current.text));
    if (hit < 0) return;
    if (listOpen) setActiveIdx(hit);
    else choose(options[hit]);
  }

  // Defaults that a caller's className may replace (cn does not merge conflicting classes).
  const has = (re: RegExp) => (className ?? "").split(/\s+/).some((c) => re.test(c));
  const size = cn(!has(/^h-/) && "h-10", !has(/^w-/) && "w-full", !has(/^text-(xs|sm|base|lg|\[)/) && "text-sm");

  const activeId = open && shown[activeIdx] ? `${id}-opt-${activeIdx}` : undefined;

  return (
    <div ref={root} className={cn("relative", has(/^w-/) ? "w-auto" : "w-full")}>
      <button
        ref={button}
        type="button"
        id={id}
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={searchable ? undefined : activeId}
        disabled={disabled}
        data-active={active || undefined}
        data-open={open || undefined}
        onClick={() => (open ? close() : openList())}
        onKeyDown={onKey}
        className={cn(
          "vk-select group flex cursor-pointer items-center gap-2 rounded-control border border-line bg-surface pr-2.5 pl-3 text-left text-ink shadow-card disabled:cursor-not-allowed disabled:opacity-60 aria-[invalid=true]:border-bad",
          size,
          className,
        )}
        {...(rest as Record<string, unknown>)}
      >
        <span className={cn("min-w-0 flex-1 truncate", !selected && "text-muted")}>{selected ? selected.label : "—"}</span>
        <ChevronDown aria-hidden className="size-4 shrink-0 text-muted transition-transform duration-200 group-data-[open=true]:rotate-180" />
      </button>
      {(required || name) && (
        <input
          tabIndex={-1}
          aria-hidden
          className="pointer-events-none absolute bottom-0 left-1/2 h-px w-px opacity-0"
          name={name}
          required={required}
          value={current}
          onChange={() => {}}
          onFocus={() => button.current?.focus()}
        />
      )}
      {open && (
        <div
          ref={panel}
          popover="manual"
          className="vk-select-panel m-0 flex flex-col overflow-hidden rounded-card border border-line bg-surface p-1 text-ink shadow-xl"
          style={
            place
              ? {
                  position: "fixed",
                  // Every side by name: a side left out falls back to the browser's 0 for popovers.
                  left: place.left,
                  right: "auto",
                  top: place.up ? "auto" : place.top,
                  bottom: place.up ? window.innerHeight - place.top : "auto",
                  minWidth: place.width,
                  maxWidth: Math.max(place.width, 360),
                  maxHeight: place.maxH,
                }
              : undefined
          }
        >
          {searchable && (
            <div className="relative mb-1 shrink-0">
              <Search aria-hidden className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted" />
              <input
                ref={searchBox}
                type="text"
                role="searchbox"
                aria-label={t("common.search", { defaultValue: "Search" })}
                aria-controls={listId}
                aria-activedescendant={activeId}
                value={query}
                placeholder={t("common.search", { defaultValue: "Search" })}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActiveIdx(0);
                }}
                onKeyDown={onKey}
                className="h-9 w-full rounded-control border border-line bg-surface-2 pr-2 pl-8 text-sm outline-none focus:border-accent"
              />
            </div>
          )}
          <ul id={listId} role="listbox" aria-labelledby={id} className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
            {shown.length === 0 && <li className="px-3 py-2 text-sm text-muted">{t("common.noMatches", { defaultValue: "No matches" })}</li>}
            {shown.map((o, i) => {
              const isSel = o.value === current;
              return (
                <li
                  key={`${o.value}-${i}`}
                  id={`${id}-opt-${i}`}
                  data-idx={i}
                  role="option"
                  aria-selected={isSel}
                  aria-disabled={o.disabled || undefined}
                  onMouseEnter={() => !o.disabled && setActiveIdx(i)}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => choose(o)}
                  className={cn(
                    "flex cursor-pointer items-center gap-2 rounded-[6px] px-2.5 py-2 text-sm",
                    i === activeIdx && "bg-surface-2",
                    isSel && "font-semibold text-accent",
                    o.disabled && "cursor-not-allowed opacity-50",
                  )}
                >
                  <span className="min-w-0 flex-1 truncate">{o.label}</span>
                  {isSel && <Check aria-hidden className="size-4 shrink-0" />}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
