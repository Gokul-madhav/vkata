import { Check, MessageSquareQuote, Plus } from "lucide-react";
import { useEffect, useId, useRef, type ComponentProps, type KeyboardEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button, cn } from "../../components/kit";

// The pieces of the agent tabs that read like a page instead of a form (Call flow, Rules).

/** Text you can click and type in, with no box around it: it grows with the words, and a line
 * appears under it while you write. */
export function PlainText({
  label,
  showLabel = true,
  value,
  onChange,
  placeholder,
  max,
  readOnly,
  oneLine,
  autoFocus,
  inputMode,
  onEnter,
  className,
}: {
  label: string;
  showLabel?: boolean;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  max: number;
  readOnly?: boolean;
  oneLine?: boolean;
  autoFocus?: boolean;
  inputMode?: "tel";
  /** Enter, in a one-line text. */
  onEnter?: () => void;
  className?: string;
}) {
  const id = useId();
  const ref = useRef<HTMLTextAreaElement>(null);
  // Browsers without CSS `field-sizing`: set the height by hand.
  useEffect(() => {
    const el = ref.current;
    if (!el || (typeof CSS !== "undefined" && CSS.supports?.("field-sizing", "content"))) return;
    el.style.height = "auto";
    if (el.scrollHeight) el.style.height = `${el.scrollHeight}px`;
  }, [value]);
  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);
  return (
    <div>
      <label htmlFor={id} className={showLabel ? "block text-[13px] text-muted" : "sr-only"}>
        {label}
      </label>
      <textarea
        ref={ref}
        id={id}
        rows={1}
        value={value}
        maxLength={max}
        readOnly={readOnly}
        inputMode={inputMode}
        placeholder={placeholder}
        onChange={(e) => onChange(oneLine ? e.target.value.replace(/\n/g, " ") : e.target.value)}
        onKeyDown={(e) => {
          if (!oneLine || e.key !== "Enter" || e.nativeEvent.isComposing) return;
          e.preventDefault();
          onEnter?.();
        }}
        className={cn(
          "block w-full resize-none border-b border-transparent bg-transparent py-1 leading-relaxed text-ink outline-none [field-sizing:content] placeholder:text-muted/70",
          !readOnly && "hover:border-line focus:border-accent",
          className,
        )}
      />
    </div>
  );
}

/** A line the agent says, shown as speech. */
export function Says({ text, clamp }: { text: string; clamp?: boolean }) {
  return (
    <span className="mt-2 flex w-fit max-w-full items-start gap-2 rounded-2xl rounded-tl-md bg-surface-2 px-3.5 py-2 text-sm text-ink">
      <MessageSquareQuote className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
      <span className={cn("min-w-0", clamp && "line-clamp-2")}>{text}</span>
    </span>
  );
}

const closeOnEscape = (close: () => void) => (e: KeyboardEvent) => {
  if (e.key !== "Escape") return;
  e.stopPropagation();
  close();
};

/** An opened item: its text with nothing around each part, and its few actions at the bottom. */
export function Opened({ children, actions, onClose, readOnly }: { children: ReactNode; actions?: ReactNode; onClose: () => void; readOnly?: boolean }) {
  const { t } = useTranslation();
  return (
    <div onKeyDown={closeOnEscape(onClose)} className="vk-rise -mx-3 space-y-4 rounded-card bg-accent-soft/50 px-3 pt-2 pb-3 ring-1 ring-accent/20 sm:-mx-4 sm:px-4">
      {children}
      <div className="flex flex-wrap items-center gap-1 border-t border-line pt-3">
        {!readOnly && actions}
        <Button autoFocus={readOnly} size="sm" variant="secondary" className="ml-auto" icon={<Check className="size-4" aria-hidden />} onClick={onClose}>
          {t("agent.flow.done")}
        </Button>
      </div>
    </div>
  );
}

/** A closed item: click anywhere on it to open it. */
export function Row({ className, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      aria-expanded={false}
      {...props}
      className={cn(
        "group -mx-3 block w-[calc(100%+1.5rem)] cursor-pointer rounded-card px-3 text-left transition-colors hover:bg-surface-2/70 focus-visible:-outline-offset-2",
        className,
      )}
    />
  );
}

export function AddButton({ children, onClick, disabled }: { children: ReactNode; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="inline-flex h-9 items-center gap-1.5 rounded-control text-sm font-medium text-accent hover:underline disabled:cursor-not-allowed disabled:opacity-50"
    >
      <Plus className="size-4" aria-hidden />
      {children}
    </button>
  );
}
