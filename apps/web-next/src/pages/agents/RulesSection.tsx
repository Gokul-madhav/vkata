import { CircleSlash, PhoneOff, ShieldCheck, Trash2, type LucideIcon } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { Objection } from "../../api/agents";
import { IconButton, StatusPill, Switch } from "../../components/kit";
import { AddButton, Opened, PlainText, Row, Says } from "./plain";
import type { SectionProps } from "./sections";

const MAX_RULES = 30;
const MAX_DOUBTS = 30;
const MAX_ENDINGS = 20;

// Closing gives the keyboard back to the row that was opened.
const backTo = (rowId: string) => window.setTimeout(() => document.getElementById(rowId)?.focus(), 0);

/** Which item of a list is open. Items left empty are dropped when another one is opened. */
function useOneOpen<T>(items: T[], onChange: (v: T[]) => void, isBlank: (x: T) => boolean, rowId: (i: number) => string) {
  const [open, setOpen] = useState<number | null>(null);
  const [times, setTimes] = useState(0); // a new key each time, so the opened text takes the cursor
  const show = (i: number) => {
    setOpen(i);
    setTimes((n) => n + 1);
  };
  const filled = items.filter((x) => !isBlank(x));
  const tidy = () => {
    if (filled.length !== items.length) onChange(filled);
  };
  return {
    open,
    times,
    openAt: (i: number) => {
      tidy();
      show(i - items.slice(0, i).filter(isBlank).length);
    },
    close: () => {
      tidy();
      setOpen(null);
      if (open !== null) backTo(rowId(open));
    },
    add: (blank: T) => {
      onChange([...filled, blank]);
      show(filled.length);
    },
    edit: (i: number, x: T) => onChange(items.map((y, j) => (j === i ? x : y))),
    remove: (i: number) => {
      onChange(items.filter((_, j) => j !== i));
      setOpen(null);
    },
  };
}

/** A list of short sentences. Click one to change it; Enter starts the next. */
function Lines({
  items,
  onChange,
  max,
  icon: Icon,
  readOnly,
  empty,
  add,
  example,
  nameOf,
  removeOf,
}: {
  items: string[];
  onChange: (v: string[]) => void;
  max: number;
  icon: LucideIcon;
  readOnly?: boolean;
  empty?: string;
  add: string;
  example: string;
  nameOf: (n: number) => string;
  removeOf: (n: number) => string;
}) {
  const { t } = useTranslation();
  const id = useId();
  const list = useOneOpen(items, onChange, (x) => !x.trim(), (i) => `${id}-${i}`);
  const writingBlank = list.open !== null && !items[list.open]?.trim();
  return (
    <div>
      {items.length === 0 && empty && <p className="mb-2 text-sm text-muted">{empty}</p>}
      <ul className="divide-y divide-line">
        {items.map((x, i) => (
          <li key={i} className={list.open === i ? "py-2" : undefined}>
            {list.open === i ? (
              <Opened
                key={list.times}
                onClose={list.close}
                readOnly={readOnly}
                actions={
                  <IconButton label={removeOf(i + 1)} onClick={() => list.remove(i)}>
                    <Trash2 className="size-4" aria-hidden />
                  </IconButton>
                }
              >
                <PlainText
                  label={nameOf(i + 1)}
                  showLabel={false}
                  value={x}
                  max={500}
                  readOnly={readOnly}
                  oneLine
                  autoFocus={!readOnly}
                  placeholder={example}
                  className="text-[15px]"
                  onChange={(v) => list.edit(i, v)}
                  onEnter={() => (x.trim() && items.length < max ? list.add("") : list.close())}
                />
              </Opened>
            ) : (
              <Row id={`${id}-${i}`} onClick={() => list.openAt(i)} className="py-2.5">
                <span className="flex items-start gap-3">
                  <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
                  <span className="min-w-0 flex-1 text-[15px] leading-snug break-words">{x}</span>
                </span>
              </Row>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <div className="mt-1 flex items-center gap-3">
          <AddButton disabled={writingBlank || items.length >= max} onClick={() => list.add("")}>
            {add}
          </AddButton>
          {items.length >= max && <span className="text-[13px] text-muted">{t("agent.flow.full", { max })}</span>}
        </div>
      )}
    </div>
  );
}

const blankDoubt = (o: Objection) => !o.objection.trim() && !o.response.trim();

/** What the caller may object, and the agent's answer, read as a short exchange. */
function Doubts({ items, onChange, readOnly }: { items: Objection[]; onChange: (v: Objection[]) => void; readOnly?: boolean }) {
  const { t } = useTranslation();
  const id = useId();
  const list = useOneOpen(items, onChange, blankDoubt, (i) => `${id}-${i}`);
  const openItem = list.open === null ? undefined : items[list.open];
  return (
    <div>
      {items.length === 0 && <p className="mb-2 text-sm text-muted">{t("agent.ui.noObjections")}</p>}
      <ul className="divide-y divide-line">
        {items.map((o, i) => (
          <li key={i} className={list.open === i ? "py-2" : undefined}>
            {list.open === i ? (
              <Opened
                key={list.times}
                onClose={list.close}
                readOnly={readOnly}
                actions={
                  <IconButton label={t("agent.f.removeObjection", { n: i + 1 })} onClick={() => list.remove(i)}>
                    <Trash2 className="size-4" aria-hidden />
                  </IconButton>
                }
              >
                <PlainText
                  label={t("agent.ui.callerSays")}
                  value={o.objection}
                  max={500}
                  readOnly={readOnly}
                  oneLine
                  autoFocus={!readOnly}
                  placeholder={t("agent.ui.rules.doubtExample")}
                  className="text-base font-semibold"
                  onChange={(objection) => list.edit(i, { ...o, objection })}
                />
                <PlainText
                  label={t("agent.ui.agentReplies")}
                  value={o.response}
                  max={1000}
                  readOnly={readOnly}
                  placeholder={t("agent.ui.rules.replyExample")}
                  className="text-[15px]"
                  onChange={(response) => list.edit(i, { ...o, response })}
                />
              </Opened>
            ) : (
              <Row id={`${id}-${i}`} onClick={() => list.openAt(i)} className="py-3">
                <span className="flex items-center gap-2">
                  <span className="min-w-0 text-[15px] leading-snug font-semibold break-words">{o.objection || t("agent.ui.rules.newDoubt")}</span>
                  {(!o.objection.trim() || !o.response.trim()) && <StatusPill tone="warn">{t("agent.flow.needsText")}</StatusPill>}
                </span>
                {o.response && <Says text={o.response} clamp />}
              </Row>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <div className="mt-1 flex items-center gap-3">
          <AddButton
            disabled={Boolean(openItem && blankDoubt(openItem)) || items.length >= MAX_DOUBTS}
            onClick={() => list.add({ objection: "", response: "" })}
          >
            {t("agent.f.addObjection")}
          </AddButton>
          {items.length >= MAX_DOUBTS && <span className="text-[13px] text-muted">{t("agent.flow.full", { max: MAX_DOUBTS })}</span>}
        </div>
      )}
    </div>
  );
}

/** One labelled text. Reads as plain words until it is clicked. */
function Words({
  label,
  value,
  max,
  example,
  readOnly,
  phone,
  needed,
  onChange,
}: {
  label: string;
  value: string;
  max: number;
  example: string;
  readOnly?: boolean;
  phone?: boolean;
  needed?: boolean;
  onChange: (v: string) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [open, setOpen] = useState(false);
  const close = () => {
    setOpen(false);
    backTo(id);
  };
  if (open)
    return (
      <Opened onClose={close} readOnly={readOnly}>
        <PlainText
          label={label}
          value={value}
          max={max}
          readOnly={readOnly}
          oneLine={phone}
          inputMode={phone ? "tel" : undefined}
          autoFocus={!readOnly}
          placeholder={example}
          className="text-[15px]"
          onChange={onChange}
          onEnter={close}
        />
      </Opened>
    );
  return (
    <Row id={id} onClick={() => setOpen(true)} className="py-2">
      <span className="flex items-center gap-2 text-[13px] text-muted">
        {label}
        {needed && !value.trim() && <StatusPill tone="warn">{t("agent.flow.needsText")}</StatusPill>}
      </span>
      {value.trim() ? (
        <span className="mt-0.5 block text-[15px] leading-relaxed break-words whitespace-pre-line">{value}</span>
      ) : (
        <span className="mt-0.5 block text-sm text-muted">{t(readOnly ? "agent.ui.rules.notSet" : "agent.ui.rules.clickToWrite")}</span>
      )}
    </Row>
  );
}

/** A limit, shown in words and set by sliding. */
function Limit({
  label,
  hint,
  shown,
  value,
  min,
  max,
  step = 1,
  disabled,
  onChange,
}: {
  label: string;
  hint: string;
  shown: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  disabled?: boolean;
  onChange: (n: number) => void;
}) {
  const id = useId();
  return (
    <div className="py-3">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-[15px] font-medium">
          {label}
        </label>
        <span className="text-[15px] font-semibold tabular-nums">{shown}</span>
      </div>
      {!disabled && (
        <input
          id={id}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          aria-valuetext={shown}
          aria-describedby={`${id}-hint`}
          onChange={(e) => onChange(Number(e.target.value))}
          className="mt-2 block w-full cursor-pointer accent-accent"
        />
      )}
      <p id={`${id}-hint`} className="mt-1 text-[13px] text-muted">
        {hint}
      </p>
    </div>
  );
}

function Part({ title, hint, action, children }: { title: string; hint: string; action?: ReactNode; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="min-w-0">
      <div className="flex items-start justify-between gap-3">
        <h2 id={id} className="text-xl font-semibold">
          {title}
        </h2>
        {action}
      </div>
      <p className="mt-1 mb-4 max-w-[68ch] text-sm text-muted">{hint}</p>
      {children}
    </section>
  );
}

/** The agent's rules, read like a page (same style as the Call flow tab): click any words to
 * change them. */
export function RulesSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const { handoff } = config;
  const m = Math.floor(config.max_call_duration_s / 60);
  const s = config.max_call_duration_s % 60;
  return (
    <div className="grid items-start gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,21rem)] xl:grid-cols-[minmax(0,1fr)_minmax(0,25rem)]">
      <div className="flex min-w-0 flex-col gap-10">
        <Part title={t("agent.ui.rules.always")} hint={t("agent.ui.rules.alwaysHint")}>
          <Lines
            items={config.conversation_rules}
            max={MAX_RULES}
            icon={ShieldCheck}
            readOnly={disabled}
            empty={t("agent.ui.rules.noRules")}
            add={t("agent.ui.rules.addRule")}
            example={t("agent.f.rulesExample")}
            nameOf={(n) => t("agent.ui.rules.rule", { n })}
            removeOf={(n) => t("agent.ui.rules.removeRule", { n })}
            onChange={(conversation_rules) => set({ conversation_rules })}
          />
        </Part>
        <Part title={t("agent.ui.rules.pushback")} hint={t("agent.ui.rules.pushbackHint")}>
          <Doubts items={config.objection_handling} readOnly={disabled} onChange={(objection_handling) => set({ objection_handling })} />
        </Part>
      </div>

      <div className="flex min-w-0 flex-col gap-10 lg:border-l lg:border-line lg:pl-10">
        <Part title={t("agent.ui.rules.ending")} hint={t("agent.ui.rules.endingHint")}>
          <Words
            label={t("agent.ui.rules.goodbye")}
            value={config.closing_instructions}
            max={4000}
            readOnly={disabled}
            example={t("agent.ui.rules.goodbyeExample")}
            onChange={(closing_instructions) => set({ closing_instructions })}
          />
          <p className="mt-4 mb-1 text-[13px] text-muted">{t("agent.ui.rules.endOn")}</p>
          <Lines
            items={config.end_call_conditions}
            max={MAX_ENDINGS}
            icon={PhoneOff}
            readOnly={disabled}
            add={t("agent.ui.rules.addEnding")}
            example={t("agent.ui.rules.endingExample")}
            nameOf={(n) => t("agent.ui.rules.endingN", { n })}
            removeOf={(n) => t("agent.ui.rules.removeEnding", { n })}
            onChange={(end_call_conditions) => set({ end_call_conditions })}
          />
        </Part>

        <Part
          title={t("agent.ui.rules.person")}
          hint={t("agent.ui.rules.personHint")}
          action={
            <Switch
              label={handoff.enabled ? t("agent.f.on") : t("agent.f.off")}
              checked={handoff.enabled}
              disabled={disabled}
              onChange={(enabled) => set({ handoff: { ...handoff, enabled } })}
            />
          }
        >
          {handoff.enabled ? (
            <div className="space-y-1">
              <Words
                label={t("agent.f.handoffWhen")}
                value={handoff.rules}
                max={4000}
                readOnly={disabled}
                example={t("agent.ui.rules.handoffExample")}
                onChange={(rules) => set({ handoff: { ...handoff, rules } })}
              />
              <Words
                label={t("agent.f.transferNumber")}
                value={handoff.transfer_number ?? ""}
                max={20}
                readOnly={disabled}
                phone
                needed
                example="+919876543210"
                onChange={(v) => set({ handoff: { ...handoff, transfer_number: v.replace(/[\s()-]/g, "") || null } })}
              />
            </div>
          ) : (
            <p className="flex items-start gap-2 text-sm text-muted">
              <CircleSlash className="mt-0.5 size-4 shrink-0" aria-hidden />
              {t("agent.ui.rules.personOff")}
            </p>
          )}
        </Part>

        <Part title={t("agent.ui.rules.limits")} hint={t("agent.ui.rules.limitsHint")}>
          <div className="-mt-2 divide-y divide-line">
            <Limit
              label={t("agent.ui.rules.maxLength")}
              hint={t("agent.ui.rules.maxLengthHint")}
              shown={s ? t("agent.ui.rules.durationSec", { m, s }) : t("agent.ui.rules.duration", { m })}
              value={config.max_call_duration_s}
              min={60}
              max={1800}
              step={30}
              disabled={disabled}
              onChange={(max_call_duration_s) => set({ max_call_duration_s })}
            />
            <Limit
              label={t("agent.ui.rules.silence")}
              hint={t("agent.ui.rules.silenceHint")}
              shown={`${config.silence_timeout_s} ${t("agent.ui.sec")}`}
              value={config.silence_timeout_s}
              min={3}
              max={30}
              disabled={disabled}
              onChange={(silence_timeout_s) => set({ silence_timeout_s })}
            />
            <Limit
              label={t("agent.ui.rules.reprompts")}
              hint={t("agent.ui.rules.repromptsHint")}
              shown={t("agent.ui.times", { count: config.silence_reprompts })}
              value={config.silence_reprompts}
              min={0}
              max={3}
              disabled={disabled}
              onChange={(silence_reprompts) => set({ silence_reprompts })}
            />
          </div>
        </Part>
      </div>
    </div>
  );
}
