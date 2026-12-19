import {
  ArrowDown,
  ArrowUp,
  Calendar,
  Check,
  ChevronRight,
  CornerDownRight,
  Hash,
  ListChecks,
  MessageSquareQuote,
  PhoneCall,
  PhoneOff,
  Plus,
  ToggleLeft,
  Trash2,
  Type,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { CallStep, CaptureField, CaptureKind } from "../../api/agents";
import { Button, cn, IconButton, StatusPill, Switch } from "../../components/kit";
import { condition, joinStep, splitStep } from "../../lib/callStep";
import type { SectionProps } from "./sections";

const MAX_STEPS = 12;
const MAX_FIELDS = 20;
const MAX_INSTRUCTIONS = 2000;

const KINDS: { key: CaptureKind; icon: LucideIcon }[] = [
  { key: "text", icon: Type },
  { key: "number", icon: Hash },
  { key: "yes_no", icon: ToggleLeft },
  { key: "choice", icon: ListChecks },
  { key: "date", icon: Calendar },
];

function captureKey(label: string, taken: string[]): string {
  const base = (label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+|_+$/g, "") || "detail").slice(0, 34);
  let key = base;
  for (let n = 2; taken.includes(key); n++) key = `${base}_${n}`;
  return key;
}

/** Text you can click and type in, with no box around it: it grows with the words, and a line
 * appears under it while you write. */
function PlainText({
  label,
  showLabel = true,
  value,
  onChange,
  placeholder,
  max,
  readOnly,
  oneLine,
  autoFocus,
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
        placeholder={placeholder}
        onChange={(e) => onChange(oneLine ? e.target.value.replace(/\n/g, " ") : e.target.value)}
        onKeyDown={(e) => {
          if (oneLine && e.key === "Enter") e.preventDefault();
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

/** One point on the call's timeline: a marker, the line down to the next point, and its content. */
function Point({ marker, tone = "soft", last, children }: { marker: ReactNode; tone?: "soft" | "strong"; last?: boolean; children: ReactNode }) {
  return (
    <li className="relative flex gap-3 pb-6 last:pb-0 sm:gap-4">
      {!last && <span aria-hidden className="absolute top-9 bottom-0 left-[15px] w-px bg-line" />}
      <span
        aria-hidden
        className={cn(
          "z-[1] grid size-8 shrink-0 place-items-center rounded-full text-[13px] font-semibold",
          tone === "strong" ? "bg-accent text-accent-ink" : "bg-surface-2 text-muted",
        )}
      >
        {marker}
      </span>
      <div className="min-w-0 flex-1 pt-1">{children}</div>
    </li>
  );
}

/** A line the agent says, shown as speech. */
function Says({ text, clamp }: { text: string; clamp?: boolean }) {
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
function Opened({ children, actions, onClose, readOnly }: { children: ReactNode; actions?: ReactNode; onClose: () => void; readOnly?: boolean }) {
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

const ROW =
  "group -mx-3 block w-[calc(100%+1.5rem)] cursor-pointer rounded-card px-3 text-left transition-colors hover:bg-surface-2/70 focus-visible:-outline-offset-2";

function AddButton({ children, onClick, disabled }: { children: ReactNode; onClick: () => void; disabled?: boolean }) {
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

function StepItem({
  step,
  n,
  total,
  open,
  rowId,
  readOnly,
  onOpen,
  onClose,
  onChange,
  onMove,
  onRemove,
}: {
  step: CallStep;
  n: number;
  total: number;
  open: boolean;
  rowId: string;
  readOnly?: boolean;
  onOpen: () => void;
  onClose: () => void;
  onChange: (patch: Partial<CallStep>) => void;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const { what, example } = splitStep(step.instructions);
  const next = condition(step.move_on_when);
  const unfinished = !step.label.trim() || !step.instructions.trim();

  if (open) {
    return (
      <Opened
        onClose={onClose}
        readOnly={readOnly}
        actions={
          <>
            <IconButton label={t("agent.flow.up", { n })} disabled={n === 1} onClick={() => onMove(-1)}>
              <ArrowUp className="size-4" aria-hidden />
            </IconButton>
            <IconButton label={t("agent.flow.down", { n })} disabled={n === total} onClick={() => onMove(1)}>
              <ArrowDown className="size-4" aria-hidden />
            </IconButton>
            <IconButton label={t("agent.flow.removeStep", { n })} onClick={onRemove}>
              <Trash2 className="size-4" aria-hidden />
            </IconButton>
          </>
        }
      >
        <PlainText
          label={t("agent.flow.stepName", { n })}
          showLabel={false}
          value={step.label}
          max={120}
          readOnly={readOnly}
          oneLine
          autoFocus={!readOnly}
          placeholder={t("agent.flow.stepNameExample")}
          className="text-[17px] font-semibold"
          onChange={(label) => onChange({ label })}
        />
        <PlainText
          label={t("agent.flow.instructions")}
          value={what}
          max={Math.max(1, MAX_INSTRUCTIONS - (example ? example.length + 20 : 0))}
          readOnly={readOnly}
          placeholder={t("agent.flow.instructionsExample")}
          className="text-[15px]"
          onChange={(v) => onChange({ instructions: joinStep(v, example) })}
        />
        <PlainText
          label={t("agent.flow.example")}
          value={example}
          max={Math.max(1, MAX_INSTRUCTIONS - what.length - 20)}
          readOnly={readOnly}
          placeholder={t("agent.flow.exampleExample")}
          className="text-[15px]"
          onChange={(v) => onChange({ instructions: joinStep(what, v) })}
        />
        <PlainText
          label={t("agent.flow.moveOn")}
          value={step.move_on_when}
          max={300}
          readOnly={readOnly}
          placeholder={t("agent.flow.moveOnExample")}
          className="text-[15px]"
          onChange={(move_on_when) => onChange({ move_on_when })}
        />
      </Opened>
    );
  }

  return (
    <button type="button" id={rowId} aria-expanded={false} onClick={onOpen} className={cn(ROW, "-my-1 py-1")}>
      <span className="flex items-center gap-2">
        <span className="min-w-0 text-[17px] leading-snug font-semibold">{step.label || t("agent.flow.newStep")}</span>
        {unfinished && <StatusPill tone="warn">{t("agent.flow.needsText")}</StatusPill>}
        <ChevronRight className="ml-auto size-4 shrink-0 text-muted opacity-50 transition-opacity group-hover:opacity-100" aria-hidden />
      </span>
      {what && <span className="mt-1 line-clamp-2 max-w-[68ch] text-sm leading-relaxed text-muted">{what}</span>}
      {example && <Says text={example} clamp />}
      {next && n < total && (
        <span className="mt-2.5 flex items-start gap-1.5 text-[13px] text-muted">
          <CornerDownRight className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          <span className="line-clamp-2">{t("agent.flow.nextWhen", { when: next })}</span>
        </span>
      )}
    </button>
  );
}

/** Options of a "one of a list" detail, written as plain words with commas between them. */
function Options({ items, onChange, readOnly }: { items: string[]; onChange: (v: string[]) => void; readOnly?: boolean }) {
  const { t } = useTranslation();
  const [text, setText] = useState(() => items.join(", "));
  return (
    <PlainText
      label={t("agent.flow.choices")}
      value={text}
      max={800}
      readOnly={readOnly}
      oneLine
      placeholder={t("agent.flow.choicesExample")}
      onChange={(v) => {
        setText(v);
        const parts = v.split(",").map((x) => x.trim().slice(0, 60)).filter(Boolean);
        onChange([...new Set(parts)].slice(0, 12));
      }}
    />
  );
}

function DetailItem({
  field: f,
  open,
  rowId,
  readOnly,
  onOpen,
  onClose,
  onChange,
  onRemove,
}: {
  field: CaptureField;
  open: boolean;
  rowId: string;
  readOnly?: boolean;
  onOpen: () => void;
  onClose: () => void;
  onChange: (patch: Partial<CaptureField>) => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const group = useId();
  const Icon = KINDS.find((k) => k.key === f.kind)?.icon ?? Type;
  const fewOptions = f.kind === "choice" && f.choices.length < 2;

  if (open) {
    return (
      <Opened
        onClose={onClose}
        readOnly={readOnly}
        actions={
          <IconButton label={t("agent.flow.removeField", { label: f.label })} onClick={onRemove}>
            <Trash2 className="size-4" aria-hidden />
          </IconButton>
        }
      >
        <PlainText
          label={t("agent.flow.fieldLabel")}
          showLabel={false}
          value={f.label}
          max={80}
          readOnly={readOnly}
          oneLine
          autoFocus={!readOnly}
          placeholder={t("agent.flow.fieldLabelExample")}
          className="text-base font-semibold"
          onChange={(label) => onChange({ label })}
        />
        <PlainText
          label={t("agent.flow.fieldHint")}
          value={f.hint}
          max={300}
          readOnly={readOnly}
          placeholder={t("agent.flow.fieldHintExample")}
          className="text-sm"
          onChange={(hint) => onChange({ hint })}
        />
        <fieldset disabled={readOnly}>
          <legend className="mb-1.5 text-[13px] text-muted">{t("agent.flow.fieldKind")}</legend>
          <div className="flex flex-wrap gap-1.5">
            {KINDS.map(({ key, icon: KindIcon }) => (
              <label
                key={key}
                className={cn(
                  "relative inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full px-3 text-[13px] has-focus-visible:outline-2 has-focus-visible:outline-accent",
                  f.kind === key ? "bg-accent font-medium text-accent-ink" : "text-muted hover:bg-surface-2 hover:text-ink",
                )}
              >
                <input
                  type="radio"
                  name={group}
                  className="sr-only"
                  checked={f.kind === key}
                  onChange={() => onChange({ kind: key, choices: key === "choice" ? f.choices : [] })}
                />
                <KindIcon className="size-3.5" aria-hidden />
                {t(`agent.flow.kinds.${key}`)}
              </label>
            ))}
          </div>
        </fieldset>
        {f.kind === "choice" && <Options items={f.choices} readOnly={readOnly} onChange={(choices) => onChange({ choices })} />}
        <Switch label={t("agent.flow.important")} checked={f.required} disabled={readOnly} onChange={(required) => onChange({ required })} />
      </Opened>
    );
  }

  const more = f.kind === "choice" && f.choices.length ? f.choices.join(", ") : f.hint;
  return (
    <button type="button" id={rowId} aria-expanded={false} onClick={onOpen} className={cn(ROW, "py-2.5")}>
      <span className="flex items-start gap-3">
        <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block text-sm leading-snug font-medium">{f.label || t("agent.flow.newField")}</span>
          {more && <span className="mt-0.5 block truncate text-[13px] text-muted">{more}</span>}
        </span>
        {!f.label.trim() || fewOptions ? (
          <StatusPill tone="warn">{t(fewOptions ? "agent.flow.needsOptions" : "agent.flow.needsText")}</StatusPill>
        ) : (
          !f.required && <span className="mt-0.5 shrink-0 text-xs text-muted">{t("agent.flow.optional")}</span>
        )}
      </span>
    </button>
  );
}

const TAB_LINK = "shrink-0 text-[13px] font-medium text-accent hover:underline";

/** The whole call on one page, read like a script: how it opens, each step, how it ends, and the
 * details to find out. Nothing looks like a form; click a step or a detail to change its words. */
export function FlowSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const id = useId();
  const steps = config.call_flow;
  const fields = config.capture_fields;
  const [openStep, setOpenStep] = useState<number | null>(null);
  const [openField, setOpenField] = useState<string | null>(null);

  // Closing gives the keyboard back to the row that was opened.
  const backTo = (rowId: string) => window.setTimeout(() => document.getElementById(rowId)?.focus(), 0);
  const greeting = config.greeting.trim();
  const ends = config.end_call_conditions.filter((x) => x.trim());

  return (
    <div className="grid items-start gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,21rem)] xl:grid-cols-[minmax(0,1fr)_minmax(0,25rem)]">
      <section aria-labelledby={`${id}-steps`} className="min-w-0">
        <h2 id={`${id}-steps`} className="text-xl font-semibold">
          {t("agent.ui.flow.title")}
        </h2>
        <p className="mt-1 mb-6 max-w-[68ch] text-sm text-muted">{t(disabled ? "agent.flow.introView" : "agent.flow.intro")}</p>

        <ol>
          <Point marker={<PhoneCall className="size-4" />}>
            <div className="flex items-baseline justify-between gap-3">
              <p className="text-sm font-medium text-muted">{t("agent.flow.starts")}</p>
              <Link to="?tab=voice" replace className={TAB_LINK}>
                {t(disabled ? "agent.flow.seeGreeting" : "agent.flow.changeGreeting")}
              </Link>
            </div>
            {greeting ? <Says text={greeting} /> : <p className="mt-1 text-sm text-muted">{t("agent.flow.noGreeting")}</p>}
          </Point>

          {steps.map((s, i) => (
            <Point key={i} marker={i + 1} tone="strong">
              <StepItem
                step={s}
                n={i + 1}
                total={steps.length}
                open={openStep === i}
                rowId={`${id}-s${i}`}
                readOnly={disabled}
                onOpen={() => setOpenStep(i)}
                onClose={() => {
                  setOpenStep(null);
                  backTo(`${id}-s${i}`);
                }}
                onChange={(patch) => set({ call_flow: steps.map((x, j) => (j === i ? { ...x, ...patch } : x)) })}
                onMove={(by) => {
                  const next = [...steps];
                  const [item] = next.splice(i, 1);
                  if (item) next.splice(i + by, 0, item);
                  set({ call_flow: next });
                  setOpenStep(i + by);
                }}
                onRemove={() => {
                  set({ call_flow: steps.filter((_, j) => j !== i) });
                  setOpenStep(null);
                }}
              />
            </Point>
          ))}

          {(steps.length === 0 || !disabled) && (
            <Point marker={<Plus className="size-4" />}>
              {steps.length === 0 && <p className="text-sm text-muted">{t("agent.flow.noSteps")}</p>}
              {!disabled && (
                <div className="-mt-1.5 flex items-center gap-3">
                  <AddButton
                    disabled={steps.length >= MAX_STEPS}
                    onClick={() => {
                      set({ call_flow: [...steps, { label: "", instructions: "", move_on_when: "" }] });
                      setOpenStep(steps.length);
                    }}
                  >
                    {t("agent.flow.addStep")}
                  </AddButton>
                  {steps.length >= MAX_STEPS && <span className="text-[13px] text-muted">{t("agent.flow.full", { max: MAX_STEPS })}</span>}
                </div>
              )}
            </Point>
          )}

          <Point marker={<PhoneOff className="size-4" />} last>
            <div className="flex items-baseline justify-between gap-3">
              <p className="text-sm font-medium text-muted">{t("agent.flow.ends")}</p>
              <Link to="?tab=rules" replace className={TAB_LINK}>
                {t(disabled ? "agent.flow.seeEnds" : "agent.flow.changeEnds")}
              </Link>
            </div>
            {ends.length > 0 ? (
              <ul className="mt-1.5 space-y-1 text-sm">
                {ends.slice(0, 4).map((x) => (
                  <li key={x}>{x}</li>
                ))}
                {ends.length > 4 && <li className="text-muted">{t("agent.flow.moreEnds", { count: ends.length - 4 })}</li>}
              </ul>
            ) : (
              <p className="mt-1 text-sm text-muted">{t("agent.flow.noEnds")}</p>
            )}
          </Point>
        </ol>
      </section>

      <section aria-labelledby={`${id}-details`} className="min-w-0 lg:border-l lg:border-line lg:pl-10">
        <h2 id={`${id}-details`} className="text-xl font-semibold">
          {t("agent.flow.fields")}
        </h2>
        <p className="mt-1 mb-4 text-sm text-muted">{t("agent.flow.fieldsHelp")}</p>
        {fields.length === 0 && <p className="mb-2 text-sm text-muted">{t("agent.flow.noFields")}</p>}
        <ul className="divide-y divide-line">
          {fields.map((f) => (
            <li key={f.key} className={openField === f.key ? "py-2" : undefined}>
              <DetailItem
                field={f}
                open={openField === f.key}
                rowId={`${id}-f-${f.key}`}
                readOnly={disabled}
                onOpen={() => setOpenField(f.key)}
                onClose={() => {
                  setOpenField(null);
                  backTo(`${id}-f-${f.key}`);
                }}
                onChange={(patch) => set({ capture_fields: fields.map((x) => (x.key === f.key ? { ...x, ...patch } : x)) })}
                onRemove={() => {
                  set({ capture_fields: fields.filter((x) => x.key !== f.key) });
                  setOpenField(null);
                }}
              />
            </li>
          ))}
        </ul>
        {!disabled && (
          <div className="mt-2 flex items-center gap-3">
            <AddButton
              disabled={fields.length >= MAX_FIELDS}
              onClick={() => {
                const key = captureKey(t("agent.flow.newField"), fields.map((x) => x.key));
                set({ capture_fields: [...fields, { key, label: "", hint: "", kind: "text", choices: [], required: false }] });
                setOpenField(key);
              }}
            >
              {t("agent.flow.addField")}
            </AddButton>
            {fields.length >= MAX_FIELDS && <span className="text-[13px] text-muted">{t("agent.flow.full", { max: MAX_FIELDS })}</span>}
          </div>
        )}
      </section>
    </div>
  );
}
