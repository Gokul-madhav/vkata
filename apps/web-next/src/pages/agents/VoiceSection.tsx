import {
  Armchair,
  AudioLines,
  Building2,
  Car,
  Check,
  Coffee,
  Headset,
  Languages,
  MessageSquareQuote,
  Mic,
  PhoneIncoming,
  Store,
  Trees,
  VolumeX,
  type LucideIcon,
} from "lucide-react";
import { useId, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type {
  AgentConfig,
  AmbientSound,
  Catalog,
  LanguageCode,
} from "../../api/agents";
import { cn, Select, Switch, Textarea } from "../../components/kit";
import { ambientSampleUrl } from "./samples";
import { chosenVoice, PreviewButton, VoiceLibrary } from "./VoiceLibrary";

const AMBIENT: { code: AmbientSound; icon: LucideIcon }[] = [
  { code: "none", icon: VolumeX },
  { code: "office", icon: Building2 },
  { code: "call_centre", icon: Headset },
  { code: "cafe", icon: Coffee },
  { code: "quiet_room", icon: Armchair },
  { code: "retail", icon: Store },
  { code: "traffic", icon: Car },
  { code: "nature", icon: Trees },
];

/** Each language's name in its own script: data, not UI text, so it is not translated. */
const NATIVE: Partial<Record<LanguageCode, string>> = {
  "en-IN": "English",
  "hi-IN": "हिन्दी",
  "te-IN": "తెలుగు",
  "ta-IN": "தமிழ்",
  "kn-IN": "ಕನ್ನಡ",
  "ml-IN": "മലയാളം",
};
const NAME_TOKEN = "{{name}}";
const GREETING_MAX = 1000;

interface Props {
  config: AgentConfig;
  set: (patch: Partial<AgentConfig>) => void;
  catalog: Catalog;
  disabled?: boolean;
}

/** "Office: phone, typing" -> ["Office", "phone, typing"] */
function splitLabel(label: string): [string, string] {
  const i = label.indexOf(":");
  return i < 0
    ? [label, ""]
    : [label.slice(0, i).trim(), label.slice(i + 1).trim()];
}

function Group({
  icon: Icon,
  title,
  hint,
  flush,
  children,
}: {
  icon: LucideIcon;
  title: string;
  hint?: string;
  /** Content not indented under the title (for the narrow two-column layout). */
  flush?: boolean;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="py-6 first:pt-0 last:pb-0">
      <div className="mb-4 flex items-start gap-3">
        <span
          aria-hidden
          className="grid size-8 shrink-0 place-items-center rounded-full bg-accent-soft text-accent"
        >
          <Icon className="size-4" strokeWidth={1.75} />
        </span>
        <div className="min-w-0">
          <h3
            id={id}
            className="font-display text-[17px] leading-tight font-semibold"
          >
            {title}
          </h3>
          {hint && <p className="mt-1 max-w-2xl text-xs text-muted">{hint}</p>}
        </div>
      </div>
      <div className={flush ? undefined : "sm:pl-11"}>{children}</div>
    </section>
  );
}

export function VoiceSection({ config, set, catalog, disabled }: Props) {
  const { t } = useTranslation();
  const lang = (code: string) => t(`languages.${code}`, { defaultValue: code });
  const first = config.languages[0] ?? "en-IN";
  const used = config.languages.map((l) => chosenVoice(config, catalog, l));
  const single = used.every((id) => id === used[0]) ? used[0] : undefined;

  /** New language list; one voice for every language stays one voice. */
  const setLanguages = (next: LanguageCode[]) => {
    if (!next.length) return;
    const voices = Object.fromEntries(
      Object.entries(config.voices).filter(([l]) => next.includes(l as LanguageCode)),
    );
    if (single) {
      for (const l of next) voices[l] = single;
    }
    set({ languages: next, voices });
  };
  const toggle = (code: LanguageCode) =>
    setLanguages(
      config.languages.includes(code)
        ? config.languages.filter((c) => c !== code)
        : [...config.languages, code],
    );
  const makeFirst = (code: LanguageCode) =>
    setLanguages([code, ...config.languages.filter((c) => c !== code)]);

  return (
    <div className="flex flex-col gap-6">
      <Panel icon={Languages} title={t("agent.f.stepLanguages")} hint={t("agent.f.languagesHint")}>
        <div className="grid gap-5 md:grid-cols-[minmax(220px,300px)_minmax(0,1fr)]">
          <div>
            <label htmlFor="vk-primary-lang" className="mb-1.5 block text-[13px] font-medium">
              {t("agent.f.primaryLanguage")}
            </label>
            <Select
              id="vk-primary-lang"
              value={first}
              disabled={disabled}
              onChange={(e) => makeFirst(e.target.value as LanguageCode)}
            >
              {catalog.languages.map(({ code }) => (
                <option key={code} value={code}>
                  {lang(code)}
                  {NATIVE[code] && NATIVE[code] !== lang(code) ? ` · ${NATIVE[code]}` : ""}
                </option>
              ))}
            </Select>
            <p className="mt-1.5 text-xs text-muted">
              {t("agent.f.opensIn", { lang: lang(first) })}
            </p>
          </div>
          <div>
            <p className="mb-2 text-[13px] font-medium">{t("agent.f.alsoSpeaks")}</p>
            <div className="flex flex-wrap gap-2">
              {catalog.languages
                .filter(({ code }) => code !== first)
                .map(({ code }) => {
                  const on = config.languages.includes(code);
                  return (
                    <button
                      key={code}
                      type="button"
                      aria-pressed={on}
                      disabled={disabled}
                      onClick={() => toggle(code)}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-control border px-3 py-1.5 text-sm transition-colors disabled:cursor-default",
                        on
                          ? "border-accent bg-accent-soft font-medium text-accent"
                          : "border-line text-muted hover:border-muted/50 hover:text-ink",
                      )}
                    >
                      {on && <Check className="size-3.5" strokeWidth={3} aria-hidden />}
                      {lang(code)}
                    </button>
                  );
                })}
            </div>
          </div>
        </div>
      </Panel>

      <Panel icon={Mic} title={t("agent.f.stepVoice")} hint={t("agent.f.stepVoiceHint")} className="@container">
        <VoiceLibrary config={config} set={set} catalog={catalog} disabled={disabled} />
      </Panel>

      <div className="divide-y divide-line rounded-card border border-line bg-surface px-5 py-6 shadow-card">
      <Group
        icon={MessageSquareQuote}
        title={t("agent.f.stepGreeting")}
        hint={t("agent.f.greetingHint", { lang: lang(first), ph: NAME_TOKEN })}
      >
        <Greeting
          value={config.greeting}
          disabled={disabled}
          onChange={(greeting) => set({ greeting })}
        />
      </Group>

      <Group icon={PhoneIncoming} title={t("agent.f.inboundGreeting")} hint={t("agent.f.inboundGreetingHint", { lang: lang(first) })}>
        <Textarea
          aria-label={t("agent.f.inboundGreeting")}
          rows={2}
          maxLength={1000}
          value={config.inbound_greeting ?? ""}
          disabled={disabled}
          placeholder={t("agent.f.inboundGreetingPlaceholder")}
          onChange={(e) => set({ inbound_greeting: e.target.value })}
        />
      </Group>

      <Group icon={Headset} title={t("agent.f.ambient")} hint={t("agent.f.ambientHint")}>
        <div className="flex flex-col gap-4">
          <Switch
            label={t("agent.f.ambientOn")}
            checked={(config.ambient_sound ?? "none") !== "none"}
            disabled={disabled}
            onChange={(on) => set({ ambient_sound: on ? "office" : "none" })}
          />
          {(config.ambient_sound ?? "none") !== "none" && <Ambient config={config} set={set} disabled={disabled} />}
        </div>
      </Group>

      <Group
        icon={AudioLines}
        title={t("agent.f.soundTitle")}
        hint={t("agent.f.soundHint")}
      >
        <div className="grid gap-6 lg:grid-cols-2">
          <Slider
            label={t("agent.f.speed")}
            min={0.5}
            max={2}
            step={0.05}
            value={config.speaking_speed}
            disabled={disabled}
            display={`${config.speaking_speed.toFixed(2)}×`}
            marks={[
              { label: t("agent.f.slower"), at: 0.5 },
              { label: t("agent.f.natural"), at: 1 },
              { label: t("agent.f.faster"), at: 2 },
            ]}
            onChange={(speaking_speed) => set({ speaking_speed })}
            reset={
              config.speaking_speed !== 1
                ? () => set({ speaking_speed: 1 })
                : undefined
            }
          />
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium">
              {t("agent.f.audioFormat")}
            </legend>
            <div className="flex flex-col gap-2">
              {catalog.audio_formats.map((f) => {
                const [title, note] = splitParens(f.label);
                const on = config.audio_format === f.code;
                return (
                  <label
                    key={f.code}
                    className={cn(
                      "flex cursor-pointer items-start gap-3 rounded-control border px-3 py-2.5 transition-colors",
                      on
                        ? "border-accent bg-accent-soft/40"
                        : "border-line hover:border-muted/50",
                    )}
                  >
                    <input
                      type="radio"
                      name="audio_format"
                      className="mt-1 size-4 accent-[var(--vk-accent)]"
                      checked={on}
                      disabled={disabled}
                      onChange={() => set({ audio_format: f.code })}
                    />
                    <span className="min-w-0">
                      <span className="block text-sm font-medium">{title}</span>
                      {note && (
                        <span className="block text-xs text-muted">{note}</span>
                      )}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        </div>
      </Group>

      </div>
    </div>
  );
}

function Panel({
  icon: Icon,
  title,
  hint,
  className,
  children,
}: {
  icon: LucideIcon;
  title: string;
  hint?: string;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={cn("min-w-0 rounded-card border border-line bg-surface shadow-card", className)}
    >
      <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="flex min-w-0 items-start gap-2.5">
          <Icon className="mt-0.5 size-4 shrink-0 text-accent" strokeWidth={2} aria-hidden />
          <div className="min-w-0">
            <h3 id={id} className="font-display text-[17px] leading-tight font-semibold">
              {title}
            </h3>
            {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
          </div>
        </div>
      </header>
      <div className="p-5">{children}</div>
    </section>
  );
}

/** "μ-law 8 kHz (Plivo default, tested)" -> ["μ-law 8 kHz", "Plivo default, tested"] */
function splitParens(label: string): [string, string] {
  const m = /^(.*?)\s*\((.*)\)\s*$/.exec(label);
  return m ? [m[1] ?? label, m[2] ?? ""] : [label, ""];
}

function Slider({
  label,
  min,
  max,
  step,
  value,
  display,
  marks,
  disabled,
  onChange,
  reset,
}: {
  label: string;
  min: number;
  max: number;
  step: number;
  value: number;
  display: string;
  /** Labels pinned under the value they name (e.g. "Natural" under 1.0). */
  marks?: { label: string; at: number }[];
  disabled?: boolean;
  onChange: (v: number) => void;
  reset?: () => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-[13px] font-medium">
          {label}
        </label>
        <span className="flex items-baseline gap-3">
          {reset && !disabled && (
            <button
              type="button"
              className="text-xs text-accent hover:underline"
              onClick={reset}
            >
              {t("agent.f.reset")}
            </button>
          )}
          <output htmlFor={id} className="font-display text-lg tabular-nums">
            {display}
          </output>
        </span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-2 w-full cursor-pointer accent-[var(--vk-accent)] disabled:cursor-not-allowed disabled:opacity-50"
      />
      {marks && (
        <div aria-hidden className="relative mt-1 h-4 text-[11px] text-muted">
          {marks.map((m) => {
            const pct = ((m.at - min) / (max - min)) * 100;
            const shift = pct <= 0 ? "0%" : pct >= 100 ? "-100%" : "-50%";
            return (
              <span
                key={m.label}
                className="absolute whitespace-nowrap"
                style={{ left: `${pct}%`, transform: `translateX(${shift})` }}
              >
                {m.label}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Ambient({
  config,
  set,
  disabled,
}: Pick<Props, "config" | "set" | "disabled">) {
  const { t } = useTranslation();
  const current = config.ambient_sound ?? "none";
  const volume = config.ambient_volume ?? 0.3;
  const on = current !== "none";
  return (
    <div className="flex flex-col gap-4">
      <div role="radiogroup" aria-label={t("agent.f.ambient")} className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
        {AMBIENT.filter((a) => a.code !== "none").map(({ code, icon: Icon }) => {
          const [name, description] = splitLabel(t(`agent.f.ambientSounds.${code}`));
          const selected = current === code;
          return (
            <div
              key={code}
              className={cn(
                "flex items-center gap-3 rounded-card border px-3 py-2.5 transition-colors",
                selected
                  ? "border-accent bg-accent-soft/40"
                  : "border-line hover:border-muted/50",
                !on && "opacity-70",
              )}
            >
              <button
                type="button"
                role="radio"
                aria-checked={selected}
                disabled={disabled}
                onClick={() => set({ ambient_sound: code })}
                className="flex min-w-0 flex-1 items-center gap-3 text-left disabled:cursor-default"
              >
                <Icon
                  className={cn("size-4 shrink-0", selected ? "text-accent" : "text-muted")}
                  strokeWidth={1.75}
                  aria-hidden
                />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{name}</span>
                  {description && (
                    <span className="block truncate text-xs text-muted">{description}</span>
                  )}
                </span>
              </button>
              <PreviewButton
                url={ambientSampleUrl(code)}
                label={t("agent.f.playAmbient", { name })}
              />
            </div>
          );
        })}
      </div>
      {on && (
        <Slider
          label={t("agent.f.ambientVolume")}
          min={0.05}
          max={1}
          step={0.05}
          value={volume}
          disabled={disabled}
          display={`${Math.round(volume * 100)}%`}
          onChange={(ambient_volume) => set({ ambient_volume })}
          reset={volume !== 0.3 ? () => set({ ambient_volume: 0.3 }) : undefined}
        />
      )}
    </div>
  );
}

function Greeting({
  value,
  onChange,
  disabled,
}: {
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const id = useId();
  const insertName = () => {
    const el = document.getElementById(id) as HTMLTextAreaElement | null;
    const start = el?.selectionStart ?? value.length;
    const end = el?.selectionEnd ?? value.length;
    onChange(
      (value.slice(0, start) + NAME_TOKEN + value.slice(end)).slice(
        0,
        GREETING_MAX,
      ),
    );
    requestAnimationFrame(() => {
      el?.focus();
      el?.setSelectionRange(
        start + NAME_TOKEN.length,
        start + NAME_TOKEN.length,
      );
    });
  };
  const parts = value.split(NAME_TOKEN);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="flex flex-col gap-2">
        <Textarea
          id={id}
          aria-label={t("agent.f.greeting")}
          value={value}
          maxLength={GREETING_MAX}
          disabled={disabled}
          rows={4}
          onChange={(e) => onChange(e.target.value)}
        />
        <div className="flex items-center justify-between gap-3 text-xs text-muted">
          {!disabled ? (
            <button
              type="button"
              className="font-medium text-accent hover:underline"
              onClick={insertName}
            >
              {t("agent.f.insertName")}
            </button>
          ) : (
            <span />
          )}
          <span className="tabular-nums">
            {value.length} / {GREETING_MAX}
          </span>
        </div>
      </div>
      <figure className="flex flex-col gap-1.5">
        <figcaption className="text-xs text-muted">
          {t("agent.f.greetingPreview")}
        </figcaption>
        <div className="w-fit max-w-full rounded-card rounded-tl-sm bg-accent-soft px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap">
          {value.trim() ? (
            parts.map((p, i) => (
              <span key={i}>
                {p}
                {i < parts.length - 1 && (
                  <span className="mx-0.5 rounded bg-surface px-1.5 py-0.5 text-xs font-medium text-accent">
                    {t("agent.f.contactName")}
                  </span>
                )}
              </span>
            ))
          ) : (
            <span className="text-muted italic">
              {t("agent.f.greetingEmpty")}
            </span>
          )}
        </div>
      </figure>
    </div>
  );
}
