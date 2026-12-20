import {
  Building2,
  Cpu,
  Ear,
  ListChecks,
  MessageCircle,
  Mic,
  ShieldCheck,
  Smile,
  Target,
  UserRound,
} from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { AgentConfig, Catalog } from "../../api/agents";
import { cn, Field, Input, Textarea } from "../../components/kit";
import { Section, TabIntro, Tip } from "./layout";

export { FlowSection } from "./FlowSection";
export { RulesSection } from "./RulesSection";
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
