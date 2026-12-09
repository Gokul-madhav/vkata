import type { AgentConfig, Catalog, LanguageCode, Objection } from "../../api/agents";
import { LANGUAGE_LABELS } from "../../api/agents";
import { Button } from "../../components/ui/Button";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ListEditor } from "../../components/ui/ListEditor";

export interface SectionProps {
  config: AgentConfig;
  set: (patch: Partial<AgentConfig>) => void;
  catalog: Catalog;
  disabled?: boolean;
}

export function BasicsSection({
  name,
  setName,
  config,
  set,
  disabled,
}: SectionProps & { name: string; setName: (v: string) => void }) {
  return (
    <div className="flex flex-col gap-4">
      <TextField label="Agent name" value={name} maxLength={120} required disabled={disabled}
        hint="The agent introduces itself with this name." onChange={(e) => setName(e.target.value)} />
      <TextField label="Description" value={config.description} maxLength={500} disabled={disabled}
        hint="One line about what this agent is for." onChange={(e) => set({ description: e.target.value })} />
      <TextAreaField label="Primary objective" value={config.primary_objective} maxLength={4000} disabled={disabled}
        placeholder="e.g. Find out what kind of flat the caller wants and book a site visit."
        onChange={(e) => set({ primary_objective: e.target.value })} />
    </div>
  );
}

export function PersonaSection({ config, set, disabled }: SectionProps) {
  return (
    <div className="flex flex-col gap-4">
      <TextAreaField label="Personality" value={config.personality} maxLength={4000} disabled={disabled}
        placeholder="e.g. Warm, patient and honest." onChange={(e) => set({ personality: e.target.value })} />
      <TextAreaField label="Communication style" value={config.communication_style} maxLength={4000} disabled={disabled}
        placeholder="e.g. Simple words, short sentences, never pushy."
        onChange={(e) => set({ communication_style: e.target.value })} />
      <TextAreaField label="Instructions" value={config.system_instructions} rows={5} maxLength={4000} disabled={disabled}
        hint="Anything else the agent must know or do. Kept in its instructions on every call."
        onChange={(e) => set({ system_instructions: e.target.value })} />
      <TextAreaField label="About the business" value={config.business_info} rows={5} maxLength={4000} disabled={disabled}
        hint="Short facts the agent always needs. Long documents belong in the knowledge base."
        onChange={(e) => set({ business_info: e.target.value })} />
    </div>
  );
}

export function VoiceSection({ config, set, catalog, disabled }: SectionProps) {
  const voices = catalog.voices[config.providers.tts.model] ?? {};
  function toggle(code: LanguageCode, on: boolean) {
    const next = on ? [...config.languages, code] : config.languages.filter((c) => c !== code);
    if (next.length) set({ languages: next });
  }
  function makeFirst(code: LanguageCode) {
    set({ languages: [code, ...config.languages.filter((c) => c !== code)] });
  }
  return (
    <div className="flex flex-col gap-5">
      <div className="max-w-xs">
        <SelectField label="Call starts in" value={config.languages[0] ?? "en-IN"} disabled={disabled}
          hint="The agent greets the caller in this language. Write the greeting below in it."
          onChange={(e) => makeFirst(e.target.value as LanguageCode)}>
          {catalog.languages.map(({ code, label }) => (
            <option key={code} value={code}>{label}</option>
          ))}
        </SelectField>
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">Languages the agent can speak</legend>
        <p className="-mt-1 text-xs text-muted">
          If the caller switches to one of these, the agent switches too, with that language's voice. Telugu and
          Hindi replies mix in English words the way people talk.
        </p>
        {catalog.languages.map(({ code, label }) => {
          const on = config.languages.includes(code);
          const first = config.languages[0] === code;
          return (
            <div key={code} className="flex flex-wrap items-center gap-3 rounded-lg border border-line px-3 py-2">
              <label className="flex flex-1 items-center gap-2 text-sm">
                <input type="checkbox" checked={on} disabled={disabled || (on && config.languages.length === 1)}
                  onChange={(e) => toggle(code, e.target.checked)} />
                {label}
                {first && <span className="text-xs text-muted">(starts the call)</span>}
              </label>
              {on && !first && !disabled && (
                <button type="button" className="text-xs font-medium text-accent" onClick={() => makeFirst(code)}>
                  Start calls in {label}
                </button>
              )}
              {on && (
                <select aria-label={`Voice for ${label}`} disabled={disabled}
                  className="rounded-md border border-line bg-surface px-2 py-1 text-xs"
                  value={config.voices[code] ?? ""}
                  onChange={(e) => set({ voices: { ...config.voices, [code]: e.target.value } })}>
                  {(voices[code] ?? []).map((v) => (
                    <option key={v} value={v}>{v}</option>
                  ))}
                </select>
              )}
            </div>
          );
        })}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Speaking speed" type="number" min={0.5} max={2} step={0.05} disabled={disabled}
          value={config.speaking_speed} hint="1 = normal. 0.5–2."
          onChange={(e) => set({ speaking_speed: Number(e.target.value) })} />
        <SelectField label="Phone audio format" value={config.audio_format} disabled={disabled}
          onChange={(e) => set({ audio_format: e.target.value as AgentConfig["audio_format"] })}>
          {catalog.audio_formats.map((f) => (
            <option key={f.code} value={f.code}>{f.label}</option>
          ))}
        </SelectField>
      </div>
      <TextAreaField label="Greeting" value={config.greeting} maxLength={1000} disabled={disabled}
        hint={`The first thing the agent says, in ${LANGUAGE_LABELS[config.languages[0] ?? "en-IN"]}.`}
        onChange={(e) => set({ greeting: e.target.value })} />
    </div>
  );
}

function ObjectionsEditor({ items, onChange, disabled }: { items: Objection[]; onChange: (o: Objection[]) => void; disabled?: boolean }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium">Objection handling</legend>
      {items.map((o, i) => (
        <div key={i} className="grid gap-2 rounded-lg border border-line p-3 sm:grid-cols-[1fr_2fr_auto]">
          <input aria-label={`Objection ${i + 1}`} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
            value={o.objection} disabled={disabled} placeholder="When the caller says…" maxLength={500}
            onChange={(e) => onChange(items.map((x, j) => (j === i ? { ...x, objection: e.target.value } : x)))} />
          <input aria-label={`Response ${i + 1}`} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
            value={o.response} disabled={disabled} placeholder="…the agent responds by…" maxLength={1000}
            onChange={(e) => onChange(items.map((x, j) => (j === i ? { ...x, response: e.target.value } : x)))} />
          {!disabled && (
            <Button onClick={() => onChange(items.filter((_, j) => j !== i))} aria-label={`Remove objection ${i + 1}`}>
              Remove
            </Button>
          )}
        </div>
      ))}
      {!disabled && items.length < 30 && (
        <div>
          <Button onClick={() => onChange([...items, { objection: "", response: "" }])}>Add objection</Button>
        </div>
      )}
    </fieldset>
  );
}

export function RulesSection({ config, set, disabled }: SectionProps) {
  return (
    <div className="flex flex-col gap-5">
      <ListEditor label="Conversation rules" items={config.conversation_rules} disabled={disabled}
        placeholder="e.g. Ask for the budget before suggesting a flat."
        onChange={(conversation_rules) => set({ conversation_rules })} />
      <ObjectionsEditor items={config.objection_handling} disabled={disabled}
        onChange={(objection_handling) => set({ objection_handling })} />
      <TextAreaField label="Closing instructions" value={config.closing_instructions} maxLength={4000} disabled={disabled}
        onChange={(e) => set({ closing_instructions: e.target.value })} />
      <ListEditor label="End the call when" items={config.end_call_conditions} disabled={disabled} max={20}
        onChange={(end_call_conditions) => set({ end_call_conditions })} />
      <fieldset className="flex flex-col gap-3 rounded-lg border border-line p-4">
        <legend className="px-1 text-sm font-medium">Human handoff</legend>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={config.handoff.enabled} disabled={disabled}
            onChange={(e) => set({ handoff: { ...config.handoff, enabled: e.target.checked } })} />
          Offer to transfer the caller to a person
        </label>
        {config.handoff.enabled && (
          <>
            <TextAreaField label="When to offer a person" value={config.handoff.rules} disabled={disabled} maxLength={4000}
              onChange={(e) => set({ handoff: { ...config.handoff, rules: e.target.value } })} />
            <TextField label="Transfer number" value={config.handoff.transfer_number ?? ""} disabled={disabled}
              placeholder="+919876543210" hint="E.164 format. The transfer itself works from the calling phase on."
              onChange={(e) => set({ handoff: { ...config.handoff, transfer_number: e.target.value || null } })} />
          </>
        )}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-3">
        <TextField label="Max call length (seconds)" type="number" min={60} max={1800} disabled={disabled}
          value={config.max_call_duration_s} onChange={(e) => set({ max_call_duration_s: Number(e.target.value) })} />
        <TextField label="Silence timeout (seconds)" type="number" min={3} max={30} disabled={disabled}
          value={config.silence_timeout_s} onChange={(e) => set({ silence_timeout_s: Number(e.target.value) })} />
        <TextField label="Re-prompts before hanging up" type="number" min={0} max={3} disabled={disabled}
          value={config.silence_reprompts} onChange={(e) => set({ silence_reprompts: Number(e.target.value) })} />
      </div>
    </div>
  );
}

export function ComplianceSection({ config, set, disabled }: SectionProps) {
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">
        These lines are played as recorded audio at the start of every call, before the AI says anything.
        They are never changed by the AI.
      </p>
      <TextAreaField label="AI-identity disclosure" value={config.ai_disclosure_line} maxLength={500} disabled={disabled} rows={2}
        hint="Optional. Spoken before the greeting. Leave empty to open with the greeting (you can say it's an AI in the greeting itself)."
        onChange={(e) => set({ ai_disclosure_line: e.target.value })} />
      <TextAreaField label="Recording disclosure" value={config.recording_disclosure_line} maxLength={500} disabled={disabled} rows={2}
        hint="Optional. Leave empty and calls are not recorded."
        onChange={(e) => set({ recording_disclosure_line: e.target.value })} />
    </div>
  );
}

export function ProvidersSection({ config, set, catalog, disabled }: SectionProps) {
  const roles = [
    { key: "stt", label: "Speech to text", options: catalog.stt },
    { key: "llm", label: "Conversation model", options: catalog.llm },
    { key: "tts", label: "Text to speech", options: catalog.tts },
  ] as const;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">Only providers measured for Indian-language calls are offered.</p>
      {roles.map(({ key, label, options }) => (
        <SelectField key={key} label={label} disabled={disabled}
          value={`${config.providers[key].provider}/${config.providers[key].model}`}
          onChange={(e) => {
            const [provider = "", ...rest] = e.target.value.split("/");
            set({ providers: { ...config.providers, [key]: { provider, model: rest.join("/") } } });
          }}>
          {options.map((o) => (
            <option key={`${o.provider}/${o.model}`} value={`${o.provider}/${o.model}`}>{o.label}</option>
          ))}
        </SelectField>
      ))}
    </div>
  );
}
