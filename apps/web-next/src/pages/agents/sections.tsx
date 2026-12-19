import {
  ArrowRight,
  AudioLines,
  Brain,
  Building2,
  CircleStop,
  Clock,
  Cpu,
  Ear,
  Hand,
  ListChecks,
  MessageCircle,
  MessageSquareQuote,
  Mic,
  PhoneForwarded,
  Plus,
  ShieldCheck,
  Smile,
  Target,
  Trash2,
  UserRound,
  Volume2,
} from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { AgentConfig, Catalog, Objection } from "../../api/agents";
import { Button, ChipInput, cn, Field, IconButton, Input, Select, Switch, Textarea } from "../../components/kit";
import { Section, TabIntro, Tip } from "./layout";

export { FlowSection } from "./FlowSection";
export { VoiceSection } from "./VoiceSection";

export interface SectionProps {
  config: AgentConfig;
  set: (patch: Partial<AgentConfig>) => void;
  catalog: Catalog;
  disabled?: boolean;
}

export function useLanguageName() {
  const { t } = useTranslation();
  return (code: string) => t(`languages.${code}`, { defaultValue: code });
}

/** Name, one-line description and the goal of every call (the Overview tab's left column). */
export function BasicsSection({
  name,
  setName,
  config,
  set,
  disabled,
}: SectionProps & { name: string; setName: (v: string) => void }) {
  const { t } = useTranslation();
  return (
    <>
      <Section icon={<UserRound />} title={t("agent.ui.identity")} hint={t("agent.ui.identityHint")}>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label={t("agent.f.name")} hint={t("agent.f.nameHint")}>
            {(p) => <Input {...p} value={name} maxLength={120} required disabled={disabled} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Field label={t("agent.f.description")} hint={t("agent.f.descriptionHint")}>
            {(p) => (
              <Input {...p} value={config.description} maxLength={500} disabled={disabled} onChange={(e) => set({ description: e.target.value })} />
            )}
          </Field>
        </div>
      </Section>
      <Section icon={<Target />} title={t("agent.ui.goal")} hint={t("agent.ui.goalHint")}>
        <Field label={t("agent.f.objective")}>
          {(p) => (
            <Textarea
              {...p}
              rows={4}
              value={config.primary_objective}
              maxLength={4000}
              disabled={disabled}
              placeholder={t("agent.f.objectiveExample")}
              onChange={(e) => set({ primary_objective: e.target.value })}
            />
          )}
        </Field>
        <Tip>{t("agent.ui.goalTip")}</Tip>
      </Section>
    </>
  );
}

export function PersonaSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const card = (
    key: "personality" | "communication_style" | "system_instructions" | "business_info",
    icon: ReactNode,
    rows: number,
  ) => (
    <Section icon={icon} title={t(`agent.ui.persona.${key}`)} hint={t(`agent.ui.persona.${key}Hint`)}>
      <Field label={t(`agent.f.${key}`)} hint={t(`agent.f.${key}Hint`, { defaultValue: "" }) || undefined}>
        {(p) => (
          <Textarea
            {...p}
            rows={rows}
            value={config[key]}
            maxLength={4000}
            disabled={disabled}
            placeholder={t(`agent.f.${key}Example`, { defaultValue: "" }) || undefined}
            onChange={(e) => set({ [key]: e.target.value })}
            className="flex-1"
          />
        )}
      </Field>
    </Section>
  );
  return (
    <>
      <TabIntro icon={<Smile />} title={t("agent.ui.persona.title")} text={t("agent.ui.persona.intro")} />
      <div className="grid gap-5 lg:grid-cols-2">
        {card("personality", <Smile />, 3)}
        {card("communication_style", <MessageCircle />, 3)}
        {card("system_instructions", <ListChecks />, 6)}
        {card("business_info", <Building2 />, 6)}
      </div>
    </>
  );
}

function ObjectionsEditor({ items, onChange, disabled }: { items: Objection[]; onChange: (o: Objection[]) => void; disabled?: boolean }) {
  const { t } = useTranslation();
  const edit = (i: number, patch: Partial<Objection>) => onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <div className="flex flex-col gap-3">
      {items.length === 0 && <p className="text-sm text-muted italic">{t("agent.ui.noObjections")}</p>}
      {items.map((o, i) => (
        <div key={i} className="grid items-start gap-2 rounded-card border border-line bg-surface-2/40 p-3 md:grid-cols-[1fr_auto_1.4fr_auto]">
          <div className="flex flex-col gap-1">
            <span className="text-xs font-medium text-muted">{t("agent.ui.callerSays")}</span>
            <Input
              aria-label={t("agent.f.objectionN", { n: i + 1 })}
              value={o.objection}
              disabled={disabled}
              placeholder={t("agent.f.whenCaller")}
              maxLength={500}
              onChange={(e) => edit(i, { objection: e.target.value })}
            />
          </div>
          <ArrowRight aria-hidden className="mt-7 hidden size-4 text-muted md:block" />
          <div className="flex flex-col gap-1">
            <span className="text-xs font-medium text-muted">{t("agent.ui.agentReplies")}</span>
            <Textarea
              aria-label={t("agent.f.responseN", { n: i + 1 })}
              value={o.response}
              disabled={disabled}
              rows={2}
              className="min-h-10"
              placeholder={t("agent.f.agentResponds")}
              maxLength={1000}
              onChange={(e) => edit(i, { response: e.target.value })}
            />
          </div>
          {!disabled && (
            <div className="flex justify-end md:mt-6">
              <IconButton label={t("agent.f.removeObjection", { n: i + 1 })} onClick={() => onChange(items.filter((_, j) => j !== i))}>
                <Trash2 className="size-4" aria-hidden />
              </IconButton>
            </div>
          )}
        </div>
      ))}
      {!disabled && items.length < 30 && (
        <div>
          <Button
            variant="secondary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => onChange([...items, { objection: "", response: "" }])}
          >
            {t("agent.f.addObjection")}
          </Button>
        </div>
      )}
    </div>
  );
}

/** A number box with its unit shown inside, e.g. "300 sec". */
function NumberWithUnit({
  label,
  hint,
  unit,
  value,
  min,
  max,
  disabled,
  onChange,
}: {
  label: string;
  hint: string;
  unit: string;
  value: number;
  min: number;
  max: number;
  disabled?: boolean;
  onChange: (n: number) => void;
}) {
  return (
    <Field label={label} hint={hint}>
      {(p) => (
        <div className="relative">
          <Input {...p} type="number" min={min} max={max} disabled={disabled} value={value} className="pr-16" onChange={(e) => onChange(Number(e.target.value))} />
          <span className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-xs text-muted">{unit}</span>
        </div>
      )}
    </Field>
  );
}

export function RulesSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const mins = Math.round(config.max_call_duration_s / 6) / 10;
  return (
    <>
      <TabIntro icon={<ListChecks />} title={t("agent.ui.rules.title")} text={t("agent.ui.rules.intro")} />
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <div className="flex flex-col gap-5">
          <Section icon={<ListChecks />} title={t("agent.ui.rules.always")} hint={t("agent.ui.rules.alwaysHint")}>
            <ChipInput
              long
              label={t("agent.f.rules")}
              items={config.conversation_rules}
              disabled={disabled}
              placeholder={t("agent.f.rulesExample")}
              onChange={(conversation_rules) => set({ conversation_rules })}
            />
          </Section>
          <Section icon={<MessageSquareQuote />} title={t("agent.ui.rules.pushback")} hint={t("agent.ui.rules.pushbackHint")}>
            <ObjectionsEditor items={config.objection_handling} disabled={disabled} onChange={(objection_handling) => set({ objection_handling })} />
          </Section>
        </div>
        <div className="flex flex-col gap-5">
          <Section icon={<CircleStop />} title={t("agent.ui.rules.ending")} hint={t("agent.ui.rules.endingHint")}>
            <Field label={t("agent.f.closing")}>
              {(p) => (
                <Textarea
                  {...p}
                  value={config.closing_instructions}
                  maxLength={4000}
                  disabled={disabled}
                  onChange={(e) => set({ closing_instructions: e.target.value })}
                />
              )}
            </Field>
            <ChipInput
              long
              label={t("agent.f.endWhen")}
              items={config.end_call_conditions}
              disabled={disabled}
              max={20}
              onChange={(end_call_conditions) => set({ end_call_conditions })}
            />
          </Section>
          <Section
            icon={<PhoneForwarded />}
            title={t("agent.ui.rules.person")}
            hint={t("agent.ui.rules.personHint")}
            action={
              <Switch
                label={config.handoff.enabled ? t("agent.f.on") : t("agent.f.off")}
                checked={config.handoff.enabled}
                disabled={disabled}
                onChange={(enabled) => set({ handoff: { ...config.handoff, enabled } })}
              />
            }
          >
            {config.handoff.enabled ? (
              <div className="grid gap-4 md:grid-cols-[1.5fr_1fr]">
                <Field label={t("agent.f.handoffWhen")}>
                  {(p) => (
                    <Textarea
                      {...p}
                      value={config.handoff.rules}
                      disabled={disabled}
                      maxLength={4000}
                      onChange={(e) => set({ handoff: { ...config.handoff, rules: e.target.value } })}
                    />
                  )}
                </Field>
                <Field label={t("agent.f.transferNumber")} hint={t("agent.f.transferHint")}>
                  {(p) => (
                    <Input
                      {...p}
                      inputMode="tel"
                      value={config.handoff.transfer_number ?? ""}
                      disabled={disabled}
                      placeholder="+919876543210"
                      onChange={(e) => set({ handoff: { ...config.handoff, transfer_number: e.target.value || null } })}
                    />
                  )}
                </Field>
              </div>
            ) : (
              <p className="flex items-center gap-2 text-sm text-muted">
                <Hand className="size-4 shrink-0" aria-hidden />
                {t("agent.ui.rules.personOff")}
              </p>
            )}
          </Section>
          <Section icon={<Clock />} title={t("agent.ui.rules.limits")} hint={t("agent.ui.rules.limitsHint")}>
            <div className="grid gap-4 sm:grid-cols-3">
              <NumberWithUnit
                label={t("agent.ui.rules.maxLength")}
                hint={t("agent.ui.rules.maxLengthHint", { mins })}
                unit={t("agent.ui.sec")}
                value={config.max_call_duration_s}
                min={60}
                max={1800}
                disabled={disabled}
                onChange={(max_call_duration_s) => set({ max_call_duration_s })}
              />
              <NumberWithUnit
                label={t("agent.ui.rules.silence")}
                hint={t("agent.ui.rules.silenceHint")}
                unit={t("agent.ui.sec")}
                value={config.silence_timeout_s}
                min={3}
                max={30}
                disabled={disabled}
                onChange={(silence_timeout_s) => set({ silence_timeout_s })}
              />
              <NumberWithUnit
                label={t("agent.ui.rules.reprompts")}
                hint={t("agent.ui.rules.repromptsHint")}
                unit={t("agent.ui.times")}
                value={config.silence_reprompts}
                min={0}
                max={3}
                disabled={disabled}
                onChange={(silence_reprompts) => set({ silence_reprompts })}
              />
            </div>
          </Section>
        </div>
      </div>
    </>
  );
}

export function ComplianceSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const heard = [
    { key: "ai", text: config.ai_disclosure_line.trim(), label: t("agent.f.aiDisclosure"), empty: t("agent.ui.compliance.skipped") },
    {
      key: "rec",
      text: config.recording_disclosure_line.trim(),
      label: t("agent.f.recordingDisclosure"),
      empty: t("agent.ui.compliance.notRecorded"),
    },
    { key: "greet", text: config.greeting.trim(), label: t("agent.f.greeting"), empty: t("agent.f.greetingEmpty") },
  ];
  return (
    <>
      <TabIntro icon={<ShieldCheck />} title={t("agent.ui.compliance.title")} text={t("agent.f.disclosuresIntro")} />
      <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
        <div className="flex flex-col gap-5">
          <Section icon={<Cpu />} title={t("agent.f.aiDisclosure")} hint={t("agent.ui.compliance.aiWhy")}>
            <Field label={t("agent.ui.compliance.line")} hint={t("agent.f.aiDisclosureHint")}>
              {(p) => (
                <Textarea
                  {...p}
                  rows={2}
                  value={config.ai_disclosure_line}
                  maxLength={500}
                  disabled={disabled}
                  onChange={(e) => set({ ai_disclosure_line: e.target.value })}
                />
              )}
            </Field>
          </Section>
          <Section icon={<Mic />} title={t("agent.f.recordingDisclosure")} hint={t("agent.ui.compliance.recWhy")}>
            <Field label={t("agent.ui.compliance.line")} hint={t("agent.f.recordingDisclosureHint")}>
              {(p) => (
                <Textarea
                  {...p}
                  rows={2}
                  value={config.recording_disclosure_line}
                  maxLength={500}
                  disabled={disabled}
                  onChange={(e) => set({ recording_disclosure_line: e.target.value })}
                />
              )}
            </Field>
          </Section>
        </div>
        <Section icon={<Ear />} title={t("agent.ui.compliance.hears")} hint={t("agent.ui.compliance.hearsHint")} className="lg:sticky lg:top-4">
          <ol className="relative ml-3 flex flex-col gap-4 border-l border-line pl-5">
            {heard.map((h, i) => (
              <li key={h.key} className="relative">
                <span
                  aria-hidden
                  className={cn(
                    "absolute top-0 -left-[33px] grid size-6 place-items-center rounded-full border-2 border-surface text-[11px] font-semibold",
                    h.text ? "bg-accent text-accent-ink" : "bg-surface-2 text-muted",
                  )}
                >
                  {i + 1}
                </span>
                <p className="text-xs font-medium text-muted">{h.label}</p>
                {h.text ? (
                  <p className="mt-1 rounded-card rounded-tl-sm bg-surface-2 px-3 py-2 text-sm">“{h.text}”</p>
                ) : (
                  <p className="mt-1 text-sm text-muted italic">{h.empty}</p>
                )}
              </li>
            ))}
          </ol>
        </Section>
      </div>
    </>
  );
}

export function ProvidersSection({ config, set, catalog, disabled }: SectionProps) {
  const { t } = useTranslation();
  const roles = [
    { key: "stt", options: catalog.stt, icon: <Ear /> },
    { key: "llm", options: catalog.llm, icon: <Brain /> },
    { key: "tts", options: catalog.tts, icon: <Volume2 /> },
  ] as const;
  return (
    <>
      <TabIntro icon={<AudioLines />} title={t("agent.ui.providers.title")} text={t("agent.ui.providers.intro")} />
      <div className="grid gap-5 md:grid-cols-3">
        {roles.map(({ key, options, icon }, i) => (
          <div key={key} className="relative flex">
            <Section icon={icon} title={t(`agent.ui.providers.${key}`)} hint={t(`agent.ui.providers.${key}Hint`)} className="flex-1">
              <Field label={t(`agent.f.provider_${key}`)}>
                {(p) => (
                  <Select
                    {...p}
                    disabled={disabled}
                    value={`${config.providers[key].provider}/${config.providers[key].model}`}
                    onChange={(e) => {
                      const [provider = "", ...rest] = e.target.value.split("/");
                      set({ providers: { ...config.providers, [key]: { provider, model: rest.join("/") } } });
                    }}
                  >
                    {options.map((o) => (
                      <option key={`${o.provider}/${o.model}`} value={`${o.provider}/${o.model}`}>
                        {o.label}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            </Section>
            {i < roles.length - 1 && (
              <span
                aria-hidden
                className="absolute top-1/2 -right-[18px] z-[1] hidden size-6 -translate-y-1/2 place-items-center rounded-full border border-line bg-surface text-muted md:grid"
              >
                <ArrowRight className="size-3.5" />
              </span>
            )}
          </div>
        ))}
      </div>
      <div className="mt-5">
        <Tip>{t("agent.f.providersIntro")}</Tip>
      </div>
    </>
  );
}
