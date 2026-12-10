import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { AgentConfig, AmbientSound, CallStep, CaptureField, CaptureKind, Catalog, LanguageCode, Objection } from "../../api/agents";
import { Button, Checkbox, ChipInput, Field, IconButton, Input, Select, Switch, Textarea } from "../../components/kit";

const AMBIENT_SOUNDS: AmbientSound[] = ["none", "office", "call_centre", "cafe", "quiet_room", "retail", "traffic", "nature"];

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

export function BasicsSection({
  name,
  setName,
  config,
  set,
  disabled,
}: SectionProps & { name: string; setName: (v: string) => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-4">
      <Field label={t("agent.f.name")} hint={t("agent.f.nameHint")}>
        {(p) => <Input {...p} value={name} maxLength={120} required disabled={disabled} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label={t("agent.f.description")} hint={t("agent.f.descriptionHint")}>
        {(p) => (
          <Input {...p} value={config.description} maxLength={500} disabled={disabled} onChange={(e) => set({ description: e.target.value })} />
        )}
      </Field>
      <Field label={t("agent.f.objective")}>
        {(p) => (
          <Textarea
            {...p}
            value={config.primary_objective}
            maxLength={4000}
            disabled={disabled}
            placeholder={t("agent.f.objectiveExample")}
            onChange={(e) => set({ primary_objective: e.target.value })}
          />
        )}
      </Field>
    </div>
  );
}

export function PersonaSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const area = (key: "personality" | "communication_style" | "system_instructions" | "business_info", rows = 3) => (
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
        />
      )}
    </Field>
  );
  return (
    <div className="flex flex-col gap-4">
      {area("personality")}
      {area("communication_style")}
      {area("system_instructions", 5)}
      {area("business_info", 5)}
    </div>
  );
}

export function VoiceSection({ config, set, catalog, disabled }: SectionProps) {
  const { t } = useTranslation();
  const lang = useLanguageName();
  const voices = catalog.voices[config.providers.tts.model] ?? {};
  const toggle = (code: LanguageCode, on: boolean) => {
    const next = on ? [...config.languages, code] : config.languages.filter((c) => c !== code);
    if (next.length) set({ languages: next });
  };
  const makeFirst = (code: LanguageCode) => set({ languages: [code, ...config.languages.filter((c) => c !== code)] });
  return (
    <div className="flex flex-col gap-5">
      <div className="max-w-xs">
        <Field label={t("agent.f.startsIn")} hint={t("agent.f.startsInHint")}>
          {(p) => (
            <Select {...p} value={config.languages[0] ?? "en-IN"} disabled={disabled} onChange={(e) => makeFirst(e.target.value as LanguageCode)}>
              {catalog.languages.map(({ code }) => (
                <option key={code} value={code}>
                  {lang(code)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-[13px] font-medium">{t("agent.f.languages")}</legend>
        <p className="-mt-1 text-xs text-muted">{t("agent.f.languagesHint")}</p>
        {catalog.languages.map(({ code }) => {
          const on = config.languages.includes(code);
          const first = config.languages[0] === code;
          return (
            <div key={code} className="flex flex-wrap items-center gap-3 rounded-control border border-line px-3 py-2">
              <div className="flex flex-1 items-center gap-2">
                <Checkbox
                  label={lang(code)}
                  checked={on}
                  disabled={disabled || (on && config.languages.length === 1)}
                  onChange={(e) => toggle(code, e.target.checked)}
                />
                {first && <span className="text-xs text-muted">({t("agent.f.startsCall")})</span>}
              </div>
              {on && !first && !disabled && (
                <button type="button" className="text-xs font-medium text-accent hover:underline" onClick={() => makeFirst(code)}>
                  {t("agent.f.startIn", { lang: lang(code) })}
                </button>
              )}
              {on && (
                <Select
                  aria-label={t("agent.f.voiceFor", { lang: lang(code) })}
                  className="h-8 w-auto text-xs"
                  disabled={disabled}
                  value={config.voices[code] ?? ""}
                  onChange={(e) => set({ voices: { ...config.voices, [code]: e.target.value } })}
                >
                  {(voices[code] ?? []).map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </Select>
              )}
            </div>
          );
        })}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("agent.f.speed")} hint={t("agent.f.speedHint")}>
          {(p) => (
            <Input
              {...p}
              type="number"
              min={0.5}
              max={2}
              step={0.05}
              disabled={disabled}
              value={config.speaking_speed}
              onChange={(e) => set({ speaking_speed: Number(e.target.value) })}
            />
          )}
        </Field>
        <Field label={t("agent.f.audioFormat")}>
          {(p) => (
            <Select
              {...p}
              value={config.audio_format}
              disabled={disabled}
              onChange={(e) => set({ audio_format: e.target.value as AgentConfig["audio_format"] })}
            >
              {catalog.audio_formats.map((f) => (
                <option key={f.code} value={f.code}>
                  {f.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("agent.f.ambient")} hint={t("agent.f.ambientHint")}>
          {(p) => (
            <Select
              {...p}
              value={config.ambient_sound ?? "none"}
              disabled={disabled}
              onChange={(e) => set({ ambient_sound: e.target.value as AmbientSound })}
            >
              {AMBIENT_SOUNDS.map((code) => (
                <option key={code} value={code}>
                  {t(`agent.f.ambientSounds.${code}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("agent.f.ambientVolume")} hint={t("agent.f.ambientVolumeHint")}>
          {(p) => (
            <Input
              {...p}
              type="number"
              min={0.05}
              max={1}
              step={0.05}
              disabled={disabled || (config.ambient_sound ?? "none") === "none"}
              value={config.ambient_volume ?? 0.3}
              onChange={(e) => set({ ambient_volume: Number(e.target.value) })}
            />
          )}
        </Field>
      </div>
      <Field label={t("agent.f.greeting")} hint={t("agent.f.greetingHint", { lang: lang(config.languages[0] ?? "en-IN"), ph: "{{name}}" })}>
        {(p) => <Textarea {...p} value={config.greeting} maxLength={1000} disabled={disabled} onChange={(e) => set({ greeting: e.target.value })} />}
      </Field>
    </div>
  );
}

function ObjectionsEditor({ items, onChange, disabled }: { items: Objection[]; onChange: (o: Objection[]) => void; disabled?: boolean }) {
  const { t } = useTranslation();
  const edit = (i: number, patch: Partial<Objection>) => onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 text-[13px] font-medium">{t("agent.f.objections")}</legend>
      {items.map((o, i) => (
        <div key={i} className="grid gap-2 rounded-card border border-line p-3 sm:grid-cols-[1fr_2fr_auto]">
          <Input
            aria-label={t("agent.f.objectionN", { n: i + 1 })}
            value={o.objection}
            disabled={disabled}
            placeholder={t("agent.f.whenCaller")}
            maxLength={500}
            onChange={(e) => edit(i, { objection: e.target.value })}
          />
          <Input
            aria-label={t("agent.f.responseN", { n: i + 1 })}
            value={o.response}
            disabled={disabled}
            placeholder={t("agent.f.agentResponds")}
            maxLength={1000}
            onChange={(e) => edit(i, { response: e.target.value })}
          />
          {!disabled && (
            <IconButton label={t("agent.f.removeObjection", { n: i + 1 })} onClick={() => onChange(items.filter((_, j) => j !== i))}>
              <Trash2 className="size-4" aria-hidden />
            </IconButton>
          )}
        </div>
      ))}
      {!disabled && items.length < 30 && (
        <div>
          <Button variant="secondary" icon={<Plus className="size-4" aria-hidden />} onClick={() => onChange([...items, { objection: "", response: "" }])}>
            {t("agent.f.addObjection")}
          </Button>
        </div>
      )}
    </fieldset>
  );
}

export function RulesSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const num = (key: "max_call_duration_s" | "silence_timeout_s" | "silence_reprompts", min: number, max: number) => (
    <Field label={t(`agent.f.${key}`)}>
      {(p) => (
        <Input {...p} type="number" min={min} max={max} disabled={disabled} value={config[key]} onChange={(e) => set({ [key]: Number(e.target.value) })} />
      )}
    </Field>
  );
  return (
    <div className="flex flex-col gap-5">
      <ChipInput
        long
        label={t("agent.f.rules")}
        items={config.conversation_rules}
        disabled={disabled}
        placeholder={t("agent.f.rulesExample")}
        onChange={(conversation_rules) => set({ conversation_rules })}
      />
      <ObjectionsEditor items={config.objection_handling} disabled={disabled} onChange={(objection_handling) => set({ objection_handling })} />
      <Field label={t("agent.f.closing")}>
        {(p) => (
          <Textarea {...p} value={config.closing_instructions} maxLength={4000} disabled={disabled} onChange={(e) => set({ closing_instructions: e.target.value })} />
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
      <fieldset className="flex flex-col gap-3 rounded-card border border-line p-4">
        <legend className="px-1 text-[13px] font-medium">{t("agent.f.handoff")}</legend>
        <Switch
          label={t("agent.f.handoffOffer")}
          checked={config.handoff.enabled}
          disabled={disabled}
          onChange={(enabled) => set({ handoff: { ...config.handoff, enabled } })}
        />
        {config.handoff.enabled && (
          <>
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
                  value={config.handoff.transfer_number ?? ""}
                  disabled={disabled}
                  placeholder="+919876543210"
                  onChange={(e) => set({ handoff: { ...config.handoff, transfer_number: e.target.value || null } })}
                />
              )}
            </Field>
          </>
        )}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-3">
        {num("max_call_duration_s", 60, 1800)}
        {num("silence_timeout_s", 3, 30)}
        {num("silence_reprompts", 0, 3)}
      </div>
    </div>
  );
}

export function ComplianceSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">{t("agent.f.disclosuresIntro")}</p>
      <Field label={t("agent.f.aiDisclosure")} hint={t("agent.f.aiDisclosureHint")}>
        {(p) => (
          <Textarea {...p} rows={2} value={config.ai_disclosure_line} maxLength={500} disabled={disabled} onChange={(e) => set({ ai_disclosure_line: e.target.value })} />
        )}
      </Field>
      <Field label={t("agent.f.recordingDisclosure")} hint={t("agent.f.recordingDisclosureHint")}>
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
    </div>
  );
}

export function ProvidersSection({ config, set, catalog, disabled }: SectionProps) {
  const { t } = useTranslation();
  const roles = [
    { key: "stt", options: catalog.stt },
    { key: "llm", options: catalog.llm },
    { key: "tts", options: catalog.tts },
  ] as const;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">{t("agent.f.providersIntro")}</p>
      {roles.map(({ key, options }) => (
        <Field key={key} label={t(`agent.f.provider_${key}`)}>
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
      ))}
    </div>
  );
}

const CAPTURE_KINDS: CaptureKind[] = ["text", "number", "yes_no", "choice", "date"];

function captureKey(label: string, taken: string[]): string {
  const base = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 36) || "detail";
  const start = /^[a-z]/.test(base) ? base : `f_${base}`.slice(0, 36);
  let key = start;
  for (let n = 2; taken.includes(key); n++) key = `${start}_${n}`;
  return key;
}

/** The call script (steps in order) and the details the agent finds out during the call. */
export function FlowSection({ config, set, disabled }: SectionProps) {
  const { t } = useTranslation();
  const steps = config.call_flow;
  const fields = config.capture_fields;
  const setStep = (i: number, patch: Partial<CallStep>) => set({ call_flow: steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  const move = (i: number, by: -1 | 1) => {
    const next = [...steps];
    const [item] = next.splice(i, 1);
    if (item) next.splice(i + by, 0, item);
    set({ call_flow: next });
  };
  const setField = (i: number, patch: Partial<CaptureField>) =>
    set({ capture_fields: fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-3">
        <div>
          <h3 className="font-semibold">{t("agent.flow.steps")}</h3>
          <p className="text-sm text-muted">{t("agent.flow.stepsHelp")}</p>
        </div>
        {steps.length === 0 && <p className="text-sm text-muted italic">{t("agent.flow.noSteps")}</p>}
        <ol className="flex flex-col gap-3">
          {steps.map((s, i) => (
            <li key={i} className="rounded-card border border-line p-4">
              <div className="mb-3 flex items-center gap-2">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent">{i + 1}</span>
                <Input
                  aria-label={t("agent.flow.stepName", { n: i + 1 })}
                  value={s.label}
                  maxLength={120}
                  disabled={disabled}
                  className="font-medium"
                  onChange={(e) => setStep(i, { label: e.target.value })}
                />
                <IconButton label={t("agent.flow.up", { n: i + 1 })} disabled={disabled || i === 0} onClick={() => move(i, -1)}>
                  <ArrowUp className="size-4" aria-hidden />
                </IconButton>
                <IconButton label={t("agent.flow.down", { n: i + 1 })} disabled={disabled || i === steps.length - 1} onClick={() => move(i, 1)}>
                  <ArrowDown className="size-4" aria-hidden />
                </IconButton>
                <IconButton
                  label={t("agent.flow.removeStep", { n: i + 1 })}
                  disabled={disabled}
                  onClick={() => set({ call_flow: steps.filter((_, j) => j !== i) })}
                >
                  <Trash2 className="size-4" aria-hidden />
                </IconButton>
              </div>
              <Field label={t("agent.flow.instructions")}>
                {(p) => (
                  <Textarea {...p} value={s.instructions} maxLength={2000} disabled={disabled} onChange={(e) => setStep(i, { instructions: e.target.value })} />
                )}
              </Field>
              <div className="mt-3">
                <Field label={t("agent.flow.moveOn")}>
                  {(p) => (
                    <Input {...p} value={s.move_on_when} maxLength={300} disabled={disabled} onChange={(e) => setStep(i, { move_on_when: e.target.value })} />
                  )}
                </Field>
              </div>
            </li>
          ))}
        </ol>
        <div>
          <Button
            variant="secondary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            disabled={disabled || steps.length >= 12}
            onClick={() => set({ call_flow: [...steps, { label: t("agent.flow.newStep"), instructions: "", move_on_when: "" }] })}
          >
            {t("agent.flow.addStep")}
          </Button>
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <div>
          <h3 className="font-semibold">{t("agent.flow.fields")}</h3>
          <p className="text-sm text-muted">{t("agent.flow.fieldsHelp")}</p>
        </div>
        {fields.length === 0 && <p className="text-sm text-muted italic">{t("agent.flow.noFields")}</p>}
        <ul className="flex flex-col gap-3">
          {fields.map((f, i) => (
            <li key={f.key} className="grid gap-3 rounded-card border border-line p-4 sm:grid-cols-[1fr_1.4fr_10rem_auto]">
              <Field label={t("agent.flow.fieldLabel")}>
                {(p) => <Input {...p} value={f.label} maxLength={80} disabled={disabled} onChange={(e) => setField(i, { label: e.target.value })} />}
              </Field>
              <Field label={t("agent.flow.fieldHint")}>
                {(p) => <Input {...p} value={f.hint} maxLength={300} disabled={disabled} onChange={(e) => setField(i, { hint: e.target.value })} />}
              </Field>
              <Field label={t("agent.flow.fieldKind")}>
                {(p) => (
                  <Select
                    {...p}
                    value={f.kind}
                    disabled={disabled}
                    onChange={(e) => {
                      const kind = e.target.value as CaptureKind;
                      setField(i, { kind, choices: kind === "choice" ? (f.choices.length ? f.choices : ["", ""]).filter(Boolean) : [] });
                    }}
                  >
                    {CAPTURE_KINDS.map((k) => (
                      <option key={k} value={k}>
                        {t(`agent.flow.kinds.${k}`)}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <div className="flex items-end gap-2 pb-1">
                <Checkbox label={t("agent.flow.important")} checked={f.required} disabled={disabled} onChange={(e) => setField(i, { required: e.target.checked })} />
                <IconButton
                  label={t("agent.flow.removeField", { label: f.label })}
                  disabled={disabled}
                  onClick={() => set({ capture_fields: fields.filter((_, j) => j !== i) })}
                >
                  <Trash2 className="size-4" aria-hidden />
                </IconButton>
              </div>
              {f.kind === "choice" && (
                <div className="sm:col-span-4">
                  <ChipInput
                    label={t("agent.flow.choices")}
                    hint={t("agent.flow.choicesHint")}
                    items={f.choices}
                    max={12}
                    disabled={disabled}
                    onChange={(choices) => setField(i, { choices })}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
        <div>
          <Button
            variant="secondary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            disabled={disabled || fields.length >= 20}
            onClick={() => {
              const label = t("agent.flow.newField");
              set({
                capture_fields: [
                  ...fields,
                  { key: captureKey(label, fields.map((x) => x.key)), label, hint: "", kind: "text", choices: [], required: false },
                ],
              });
            }}
          >
            {t("agent.flow.addField")}
          </Button>
        </div>
      </section>
    </div>
  );
}
