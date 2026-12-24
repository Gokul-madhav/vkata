import { Check, X } from "lucide-react";
import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "./Button";
import { cn } from "./cn";
import { Input } from "./form";

/** Events in order (status history, audit): newest last, the latest dot in the accent. */
export function Timeline({
  items,
}: {
  items: { key: string; title: ReactNode; meta?: ReactNode; muted?: boolean }[];
}) {
  return (
    <ol className="relative ml-1.5 flex flex-col gap-3 border-l border-line pl-4 text-sm">
      {items.map((it, i) => (
        <li key={it.key} className={cn("relative", it.muted && "opacity-50")}>
          <span
            aria-hidden
            className={cn(
              "absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-surface",
              i === items.length - 1 ? "bg-accent" : "bg-line",
            )}
          />
          <p className="font-medium">{it.title}</p>
          {it.meta && <p className="text-xs text-muted">{it.meta}</p>}
        </li>
      ))}
    </ol>
  );
}

/** Steps of a wizard. Done steps can be revisited; later ones cannot be skipped to. */
export function Stepper({
  steps,
  current,
  onStep,
  variant = "pills",
}: {
  steps: string[];
  current: number;
  onStep?: (index: number) => void;
  /** "pills": numbered labels in a row. "dots": numbered circles joined by a line (labels read
   * by screen readers and shown on hover). */
  variant?: "pills" | "dots";
}) {
  const { t } = useTranslation();
  if (variant === "dots") {
    return (
      <nav aria-label={t("wizard.progress")}>
        <ol className="flex items-center">
          {steps.map((s, i) => {
            const done = i < current;
            const now = i === current;
            return (
              <li key={s} className="flex items-center">
                <button
                  type="button"
                  title={s}
                  disabled={!done || !onStep}
                  aria-current={now ? "step" : undefined}
                  onClick={() => onStep?.(i)}
                  className={cn(
                    "grid size-8 place-items-center rounded-full border text-[13px] font-semibold transition-colors",
                    done && "border-ok bg-ok text-white hover:brightness-110",
                    now && "border-accent bg-accent text-accent-ink ring-4 ring-accent/15",
                    !now && !done && "border-line bg-surface text-muted",
                  )}
                >
                  {done ? <Check className="size-4" strokeWidth={3} aria-hidden /> : i + 1}
                  <span className="sr-only">
                    {s} {done ? t("wizard.done") : now ? t("wizard.current") : ""}
                  </span>
                </button>
                {i < steps.length - 1 && (
                  <span aria-hidden className={cn("mx-2 h-px w-8 sm:w-10", i < current ? "bg-ok" : "bg-line")} />
                )}
              </li>
            );
          })}
        </ol>
      </nav>
    );
  }
  return (
    <nav aria-label={t("wizard.progress")}>
      <ol className="flex flex-wrap items-center gap-2">
        {steps.map((s, i) => {
          const done = i < current;
          const now = i === current;
          return (
            <li key={s} className="flex items-center gap-2">
              <button
                type="button"
                disabled={!done || !onStep}
                aria-current={now ? "step" : undefined}
                onClick={() => onStep?.(i)}
                className={cn(
                  "inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[13px]",
                  now && "border-accent bg-accent-soft font-semibold text-ink",
                  done && "border-line text-ink hover:bg-surface-2",
                  !now && !done && "border-line text-muted",
                )}
              >
                <span
                  className={cn(
                    "grid size-5 place-items-center rounded-full text-[11px] font-semibold",
                    done ? "bg-ok text-white" : now ? "bg-accent text-accent-ink" : "bg-surface-2 text-muted",
                  )}
                  aria-hidden
                >
                  {done ? <Check className="size-3" strokeWidth={3} /> : i + 1}
                </span>
                {s}
                <span className="sr-only">{done ? t("wizard.done") : now ? t("wizard.current") : ""}</span>
              </button>
              {i < steps.length - 1 && <span aria-hidden className="h-px w-4 bg-line" />}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/** A short list of strings as chips: add with Enter or the button, remove per chip. */
export function ChipInput({
  label,
  hint,
  items,
  onChange,
  placeholder,
  disabled,
  max = 30,
  long = false,
}: {
  label: string;
  hint?: string;
  items: string[];
  onChange: (items: string[]) => void;
  placeholder?: string;
  disabled?: boolean;
  max?: number;
  /** Sentences (rules, conditions): shown as a list, not chips. */
  long?: boolean;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (!v || items.includes(v) || items.length >= max) return;
    onChange([...items, v]);
    setDraft("");
  };
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-[13px] font-medium">{label}</legend>
      {hint && <p className="-mt-1 text-xs text-muted">{hint}</p>}
      {items.length > 0 && (
        <ul className={cn(long ? "flex flex-col gap-1.5" : "flex flex-wrap gap-1.5")}>
          {items.map((item, i) => (
            <li
              key={item}
              className={cn(
                "flex items-start gap-2 bg-surface-2 text-sm",
                long ? "rounded-control px-3 py-2" : "rounded-full py-0.5 pr-1 pl-2.5",
              )}
            >
              <span className="min-w-0 flex-1 break-words">{item}</span>
              {!disabled && (
                <button
                  type="button"
                  className="grid size-5 shrink-0 place-items-center rounded-full text-muted hover:bg-line hover:text-bad"
                  aria-label={t("chips.remove", { item })}
                  onClick={() => onChange(items.filter((_, j) => j !== i))}
                >
                  <X className="size-3.5" aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {!disabled && items.length < max && (
        <div className="flex gap-2">
          <Input
            aria-label={t("chips.add", { label })}
            value={draft}
            maxLength={500}
            placeholder={placeholder}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add();
              }
            }}
          />
          <Button variant="secondary" onClick={add} disabled={!draft.trim()}>
            {t("chips.addButton")}
          </Button>
        </div>
      )}
    </fieldset>
  );
}

/** Text input with suggestions (WAI-ARIA combobox, list autocomplete). Free text is allowed;
 * picking a suggestion fills it in. */
export function Combobox({
  label,
  value,
  onChange,
  options,
  placeholder,
  hint,
  inputMode,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label?: string }[];
  placeholder?: string;
  hint?: string;
  inputMode?: "tel" | "text" | "email";
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const input = useRef<HTMLInputElement>(null);
  const q = value.trim().toLowerCase();
  const shown = options
    .filter((o) => !q || o.value.toLowerCase().includes(q) || (o.label ?? "").toLowerCase().includes(q))
    .slice(0, 8);

  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      setOpen(true);
      setActive((a) => Math.min(shown.length - 1, a + 1));
    } else if (e.key === "ArrowUp") setActive((a) => Math.max(0, a - 1));
    else if (e.key === "Enter" && open && active >= 0 && shown[active]) {
      onChange(shown[active].value);
      setOpen(false);
    } else if (e.key === "Escape" && open && shown.length > 0) setOpen(false);
    else return; // with nothing to close here, Escape closes the dialog around it
    e.preventDefault();
  }

  return (
    <div className="relative space-y-1.5">
      <label htmlFor={id} className="block text-[13px] font-medium">
        {label}
      </label>
      <Input
        ref={input}
        id={id}
        role="combobox"
        aria-expanded={open && shown.length > 0}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 ? `${id}-opt-${active}` : undefined}
        aria-describedby={hint ? `${id}-hint` : undefined}
        autoComplete="off"
        inputMode={inputMode}
        value={value}
        placeholder={placeholder}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
          setActive(-1);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKey}
      />
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-muted">
          {hint}
        </p>
      )}
      {open && shown.length > 0 && (
        <ul
          id={`${id}-list`}
          role="listbox"
          aria-label={label}
          className="absolute top-[4.25rem] right-0 left-0 z-40 max-h-64 overflow-y-auto rounded-card border border-line bg-surface p-1 shadow-lg"
        >
          {shown.map((o, i) => (
            <li
              key={o.value}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault();
                onChange(o.value);
                setOpen(false);
              }}
              className={cn("cursor-pointer rounded-[6px] px-2.5 py-1.5 text-sm", i === active ? "bg-surface-2" : "hover:bg-surface-2")}
            >
              <span className="tabular-nums">{o.value}</span>
              {o.label && <span className="ml-2 text-muted">{o.label}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Columns of cards (follow-ups by status). Moving a card is a button on the card, not a
 * drag, so it works with a keyboard and on phones. */
export function Kanban<T>({
  columns,
  cardKey,
  renderCard,
  label,
}: {
  columns: { key: string; title: ReactNode; items: T[] }[];
  cardKey: (item: T) => string;
  renderCard: (item: T) => ReactNode;
  label: string;
}) {
  const { t } = useTranslation();
  return (
    <div role="group" aria-label={label} className="grid gap-4 md:grid-cols-3">
      {columns.map((col) => (
        <section key={col.key} aria-label={typeof col.title === "string" ? col.title : undefined} className="min-w-0 rounded-card bg-surface-2/60 p-3">
          <h3 className="mb-3 flex items-center justify-between px-1 text-sm font-semibold">
            {col.title}
            <span className="text-xs font-normal text-muted">{col.items.length}</span>
          </h3>
          {col.items.length === 0 ? (
            <p className="px-1 py-4 text-center text-xs text-muted">{t("kanban.empty")}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {col.items.map((it) => (
                <li key={cardKey(it)}>{renderCard(it)}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}
