/** Lead page builder for instant leads: a short brief about the business (4 steps: business,
 * photos, look, form fields) beside a live picture of the page, then AI writes the page. After that, the look and the form fields can be
 * changed at no cost (LookAndForm). */
import { ArrowLeft, ArrowRight, Building2, Check, FormInput, ImageIcon, Loader2, Lock, Palette, Sparkles } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { FormField, InstantSetup, LeadPage, PageBrief, PageStyle } from "../../api/instant";
import { Button, Field, Input, Switch, Textarea, cn } from "../../components/kit";
import { MediaPicker, PageMock } from "./PageMedia";

const STYLES: PageStyle[] = ["fresh", "bold", "elegant", "warm", "minimal"];
const ACCENTS: Record<string, string> = {
  violet: "#6d4aed",
  teal: "#0f766e",
  blue: "#2563eb",
  green: "#15803d",
  orange: "#c2410c",
  rose: "#be123c",
  slate: "#334155",
  gold: "#a16207",
};
const FORM_FIELDS: FormField[] = ["email", "city", "best_time", "service", "budget", "message"];

// Little picture of each look: background, card, ink, heading font.
const SWATCH: Record<PageStyle, { bg: string; card: string; ink: string; serif?: boolean; radius: number }> = {
  fresh: { bg: "linear-gradient(135deg,#ede9ff,#ffffff)", card: "#ffffff", ink: "#14131a", radius: 10 },
  bold: { bg: "radial-gradient(circle at 80% 0%,#6d4aed,#0c0b10 70%)", card: "#16151d", ink: "#ffffff", radius: 8 },
  elegant: { bg: "linear-gradient(180deg,#f3ece2,#faf7f2)", card: "#fffdf9", ink: "#1f1b16", serif: true, radius: 3 },
  warm: { bg: "linear-gradient(135deg,#ffe1c7,#fff3e6)", card: "#ffffff", ink: "#2a1d14", radius: 12 },
  minimal: { bg: "#ffffff", card: "#ffffff", ink: "#111111", radius: 4 },
};

export function StylePicker({ value, accent, onChange, disabled }: { value: PageStyle; accent: string; onChange: (s: PageStyle) => void; disabled?: boolean }) {
  const { t } = useTranslation();
  const color = ACCENTS[accent] ?? ACCENTS.violet;
  return (
    <div role="radiogroup" aria-label={t("pagebrief.lookTitle")} className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
      {STYLES.map((s) => {
        const sw = SWATCH[s];
        const on = value === s;
        return (
          <button
            key={s}
            type="button"
            role="radio"
            aria-checked={on}
            disabled={disabled}
            onClick={() => onChange(s)}
            className={cn(
              "group overflow-hidden rounded-xl border text-left transition focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:outline-none disabled:opacity-60",
              on ? "border-accent ring-2 ring-accent/30" : "border-line hover:border-accent/50",
            )}
          >
            <span aria-hidden className="grid h-28 grid-cols-[1.2fr_.8fr] gap-2 p-3 transition-transform group-hover:scale-[1.02]" style={{ background: sw.bg }}>
              <span className="min-w-0">
                <span className="block h-1.5 w-8 rounded-full" style={{ background: color }} />
                <span
                  className="mt-1.5 line-clamp-3 block text-[12.5px] leading-[1.1] font-extrabold"
                  style={{ color: sw.ink, fontFamily: sw.serif ? "Georgia,serif" : undefined }}
                >
                  {t(`pagebrief.styles.${s}.sample`)}
                </span>
                <span className="mt-1.5 flex gap-1">
                  <span className="size-1.5 rounded-full" style={{ background: color }} />
                  <span className="h-1.5 w-10 rounded-full opacity-30" style={{ background: sw.ink }} />
                </span>
              </span>
              <span className="flex flex-col gap-1 border border-black/5 p-1.5 shadow-sm" style={{ background: sw.card, borderRadius: sw.radius }}>
                <span className="h-2 rounded-sm border border-black/10" />
                <span className="h-2 rounded-sm border border-black/10" />
                <span className="mt-auto h-2.5 rounded-full" style={{ background: color }} />
              </span>
            </span>
            <span className="flex items-center justify-between gap-2 border-t border-line bg-surface px-3 py-2">
              <span>
                <span className="block text-sm font-semibold">{t(`pagebrief.styles.${s}.name`)}</span>
                <span className="block text-[11.5px] text-muted">{t(`pagebrief.styles.${s}.hint`)}</span>
              </span>
              {on && <Check className="size-4 shrink-0 text-accent" aria-hidden />}
            </span>
          </button>
        );
      })}
    </div>
  );
}

export function AccentPicker({ value, onChange, allowAuto, disabled }: { value: string; onChange: (a: string) => void; allowAuto?: boolean; disabled?: boolean }) {
  const { t } = useTranslation();
  return (
    <div role="radiogroup" aria-label={t("pagebrief.colour")} className="flex flex-wrap items-center gap-2">
      {allowAuto && (
        <button
          type="button"
          role="radio"
          aria-checked={value === "auto"}
          disabled={disabled}
          onClick={() => onChange("auto")}
          className={cn(
            "h-8 rounded-full border px-3 text-xs font-medium",
            value === "auto" ? "border-accent bg-accent-soft text-accent" : "border-line text-muted hover:text-ink",
          )}
        >
          {t("pagebrief.colourAuto")}
        </button>
      )}
      {Object.entries(ACCENTS).map(([key, hex]) => (
        <button
          key={key}
          type="button"
          role="radio"
          aria-checked={value === key}
          aria-label={t(`pagebrief.colours.${key}`)}
          title={t(`pagebrief.colours.${key}`)}
          disabled={disabled}
          onClick={() => onChange(key)}
          className={cn("grid size-8 place-items-center rounded-full ring-offset-2 ring-offset-surface", value === key && "ring-2 ring-ink/70")}
          style={{ background: hex }}
        >
          {value === key && <Check className="size-4 text-white" aria-hidden />}
        </button>
      ))}
    </div>
  );
}

export function FieldPicker({ value, onChange, disabled }: { value: FormField[]; onChange: (f: FormField[]) => void; disabled?: boolean }) {
  const { t } = useTranslation();
  const toggle = (f: FormField) => onChange(value.includes(f) ? value.filter((x) => x !== f) : [...value, f]);
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {(["name", "phone"] as const).map((f) => (
        <div key={f} className="flex items-center gap-3 rounded-xl border border-line bg-surface-2 px-3.5 py-2.5 text-sm">
          <Lock className="size-4 text-muted" aria-hidden />
          <span className="flex-1 font-medium">{t(`pagebrief.fields.${f}`)}</span>
          <span className="text-xs text-muted">{t("pagebrief.always")}</span>
        </div>
      ))}
      {FORM_FIELDS.map((f) => {
        const on = value.includes(f);
        return (
          <label
            key={f}
            className={cn(
              "flex cursor-pointer items-center gap-3 rounded-xl border px-3.5 py-2.5 text-sm transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40",
              on ? "border-accent bg-accent-soft" : "border-line hover:border-accent/50",
              disabled && "cursor-not-allowed opacity-60",
            )}
          >
            <input type="checkbox" className="size-4 accent-[var(--vk-accent)]" checked={on} disabled={disabled} onChange={() => toggle(f)} />
            <span className="flex-1">
              <span className="block font-medium">{t(`pagebrief.fields.${f}`)}</span>
              <span className="block text-xs text-muted">{t(`pagebrief.fieldHints.${f}`)}</span>
            </span>
          </label>
        );
      })}
    </div>
  );
}

const EMPTY: PageBrief = {
  business_name: "",
  what_you_do: "",
  customers: "",
  location: "",
  strengths: "",
  offers: "",
  style: "fresh",
  accent: "auto",
  form_fields: [],
  ask_question: true,
};

const STEP_ICONS = [Building2, ImageIcon, Palette, FormInput];

function StepBar({ step, onPick, canPick }: { step: number; onPick: (i: number) => void; canPick: (i: number) => boolean }) {
  const { t } = useTranslation();
  const names = [t("pagebrief.stepBusiness"), t("pagemedia.step"), t("pagebrief.stepLook"), t("pagebrief.stepForm")];
  return (
    <ol className="grid grid-cols-4 gap-2">
      {names.map((n, i) => {
        const Icon = STEP_ICONS[i] ?? Check;
        const state = i < step ? "done" : i === step ? "now" : "next";
        return (
          <li key={n}>
            <button
              type="button"
              disabled={!canPick(i)}
              onClick={() => onPick(i)}
              aria-current={state === "now" ? "step" : undefined}
              className="group flex w-full flex-col gap-2 text-left disabled:cursor-not-allowed"
            >
              <span className={cn("h-1.5 rounded-full transition-colors", state === "next" ? "bg-white/25" : "bg-white")} />
              <span className={cn("flex items-center gap-1.5 text-[12.5px] font-semibold", state === "next" ? "text-white/60" : "text-white")}>
                {state === "done" ? <Check className="size-3.5" aria-hidden /> : <Icon className="size-3.5" aria-hidden />}
                <span className="truncate">{n}</span>
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

const LAST = 3;

/** The 4-step brief beside a live picture of the page. `onBuild` gets the finished brief. */
export function BriefWizard({
  start,
  setup,
  agentId,
  credits,
  busy,
  disabled,
  onBuild,
  footer,
}: {
  start: Partial<PageBrief>;
  setup: InstantSetup;
  agentId: string;
  credits: number;
  busy: boolean;
  disabled?: boolean;
  onBuild: (b: PageBrief) => void;
  footer?: ReactNode;
}) {
  const { t } = useTranslation();
  const [b, setB] = useState<PageBrief>({ ...EMPTY, ...start });
  const [step, setStep] = useState(0);
  const set = <K extends keyof PageBrief>(k: K, v: PageBrief[K]) => setB((x) => ({ ...x, [k]: v }));
  const text = (k: "business_name" | "what_you_do" | "customers" | "location" | "strengths" | "offers") => (e: { target: { value: string } }) =>
    set(k, e.target.value);
  const businessOk = b.business_name.trim().length >= 2 && b.what_you_do.trim().length >= 10;
  const accentHex = ACCENTS[b.accent === "auto" ? "violet" : b.accent] ?? "#6d4aed";
  const titles = [t("pagebrief.h.business"), t("pagemedia.title"), t("pagebrief.h.look"), t("pagebrief.h.form")];
  const subs = [t("pagebrief.s.business"), t("pagemedia.sub"), t("pagebrief.s.look"), t("pagebrief.s.form")];

  return (
    <div className="overflow-hidden rounded-3xl border border-line bg-surface shadow-card">
      <div
        className="relative overflow-hidden px-5 pt-5 pb-5 text-white sm:px-7 sm:pt-6"
        style={{ background: `linear-gradient(120deg, ${accentHex}, color-mix(in srgb, ${accentHex} 45%, #0b0614))` }}
      >
        <span aria-hidden className="absolute -top-24 -right-16 size-64 rounded-full border border-white/15" />
        <span aria-hidden className="absolute -right-4 -bottom-28 size-48 rounded-full border border-white/10" />
        <div className="relative flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="flex items-center gap-2 text-xs font-semibold tracking-wide text-white/80 uppercase">
              <Sparkles className="size-4" aria-hidden />
              {t("pagebrief.title")}
            </p>
            <p className="mt-1 font-display text-2xl font-semibold">{titles[step]}</p>
            <p className="mt-1 max-w-xl text-sm text-white/80">{subs[step]}</p>
          </div>
          <span className="rounded-full bg-white/15 px-3 py-1 text-xs font-semibold backdrop-blur">
            {t("pagebrief.stepOf", { n: step + 1, total: LAST + 1 })}
          </span>
        </div>
        <div className="relative mt-5">
          <StepBar step={step} onPick={setStep} canPick={(i) => !busy && (i <= step || businessOk)} />
        </div>
      </div>

      <div className="grid gap-6 p-5 sm:p-7 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          {step === 0 && (
            <div className="grid gap-4 md:grid-cols-2">
              <Field label={t("pagebrief.name")}>
                {(p) => <Input {...p} value={b.business_name} maxLength={80} disabled={disabled} onChange={text("business_name")} placeholder={t("pagebrief.namePh")} />}
              </Field>
              <Field label={t("pagebrief.location")} hint={t("pagebrief.optional")}>
                {(p) => <Input {...p} value={b.location} maxLength={120} disabled={disabled} onChange={text("location")} placeholder={t("pagebrief.locationPh")} />}
              </Field>
              <div className="md:col-span-2">
                <Field label={t("pagebrief.what")} hint={t("pagebrief.whatHint")}>
                  {(p) => <Textarea {...p} rows={3} value={b.what_you_do} maxLength={800} disabled={disabled} onChange={text("what_you_do")} placeholder={t("pagebrief.whatPh")} />}
                </Field>
              </div>
              <Field label={t("pagebrief.customers")} hint={t("pagebrief.optional")}>
                {(p) => <Textarea {...p} rows={2} value={b.customers} maxLength={400} disabled={disabled} onChange={text("customers")} placeholder={t("pagebrief.customersPh")} />}
              </Field>
              <Field label={t("pagebrief.strengths")} hint={t("pagebrief.optional")}>
                {(p) => <Textarea {...p} rows={2} value={b.strengths} maxLength={800} disabled={disabled} onChange={text("strengths")} placeholder={t("pagebrief.strengthsPh")} />}
              </Field>
              <div className="md:col-span-2">
                <Field label={t("pagebrief.offers")} hint={t("pagebrief.offersHint")}>
                  {(p) => <Input {...p} value={b.offers} maxLength={500} disabled={disabled} onChange={text("offers")} placeholder={t("pagebrief.offersPh")} />}
                </Field>
              </div>
            </div>
          )}

          {step === 1 && <MediaPicker setup={setup} agentId={agentId} disabled={disabled} />}

          {step === 2 && (
            <div className="flex flex-col gap-6">
              <div>
                <p className="mb-2 text-sm font-semibold">{t("pagebrief.lookTitle")}</p>
                <StylePicker value={b.style} accent={b.accent === "auto" ? "violet" : b.accent} disabled={disabled} onChange={(s) => set("style", s)} />
              </div>
              <div>
                <p className="mb-2 text-sm font-semibold">{t("pagebrief.colour")}</p>
                <AccentPicker value={b.accent} allowAuto disabled={disabled} onChange={(a) => set("accent", a)} />
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="flex flex-col gap-4">
              <div>
                <p className="text-sm font-semibold">{t("pagebrief.formTitle")}</p>
                <p className="mb-3 text-[13px] text-muted">{t("pagebrief.formHint")}</p>
                <FieldPicker value={b.form_fields} disabled={disabled} onChange={(f) => set("form_fields", f)} />
              </div>
              <Switch label={t("pagebrief.askQuestion")} checked={b.ask_question} disabled={disabled} onChange={(v) => set("ask_question", v)} />
              <p className="-mt-2 text-xs text-muted">{t("pagebrief.askQuestionHint")}</p>
            </div>
          )}
        </div>

        <aside className="hidden lg:block">
          <div className="sticky top-4 flex flex-col gap-3">
            <p className="text-xs font-semibold tracking-wide text-muted uppercase">{t("pagebrief.livePreview")}</p>
            <PageMock
              name={b.business_name.trim()}
              line={b.location.trim()}
              style={b.style}
              accent={accentHex}
              media={setup.media}
              pagePath={setup.page_path}
              fields={b.form_fields.length + (b.ask_question ? 1 : 0)}
            />
            <p className="text-xs text-muted">{t("pagebrief.livePreviewHint")}</p>
          </div>
        </aside>
      </div>

      <div className="flex flex-wrap items-center gap-3 border-t border-line bg-surface-2/60 px-5 py-4 sm:px-7">
        {step > 0 && (
          <Button variant="ghost" icon={<ArrowLeft className="size-4" aria-hidden />} disabled={busy} onClick={() => setStep(step - 1)}>
            {t("pagebrief.back")}
          </Button>
        )}
        {step < LAST ? (
          <Button icon={<ArrowRight className="size-4" aria-hidden />} disabled={step === 0 && !businessOk} onClick={() => setStep(step + 1)}>
            {step === 1 && setup.media.photos.length === 0 && !setup.media.logo ? t("pagemedia.skip") : t("pagebrief.next")}
          </Button>
        ) : (
          <Button
            disabled={disabled || busy || !businessOk}
            icon={busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Sparkles className="size-4" aria-hidden />}
            onClick={() => onBuild({ ...b, business_name: b.business_name.trim() })}
          >
            {busy ? t("instant.page.building") : t("instant.page.build", { n: credits })}
          </Button>
        )}
        {step === 0 && !businessOk && <span className="text-xs text-muted">{t("pagebrief.needWhat")}</span>}
        {busy && <span className="text-xs text-muted">{t("pagebrief.buildingHint")}</span>}
        {footer}
      </div>
    </div>
  );
}

/** After the page is built: change the look, colour and form fields for free. */
export function LookAndForm({
  page,
  busy,
  disabled,
  onSave,
}: {
  page: LeadPage;
  busy: boolean;
  disabled?: boolean;
  onSave: (next: LeadPage) => void;
}) {
  const { t } = useTranslation();
  const [style, setStyle] = useState<PageStyle>(page.style ?? "fresh");
  const [accent, setAccent] = useState(page.accent);
  const [fields, setFields] = useState<FormField[]>(page.form_fields ?? []);
  const dirty =
    style !== (page.style ?? "fresh") || accent !== page.accent || fields.join() !== (page.form_fields ?? []).join();
  return (
    <div className="flex flex-col gap-4">
      <div>
        <p className="mb-2 text-sm font-semibold">{t("pagebrief.lookTitle")}</p>
        <StylePicker value={style} accent={accent} disabled={disabled} onChange={setStyle} />
      </div>
      <div>
        <p className="mb-2 text-sm font-semibold">{t("pagebrief.colour")}</p>
        <AccentPicker value={accent} disabled={disabled} onChange={setAccent} />
      </div>
      <div>
        <p className="mb-2 text-sm font-semibold">{t("pagebrief.formTitle")}</p>
        <FieldPicker value={fields} disabled={disabled} onChange={setFields} />
      </div>
      <div className="flex items-center gap-3">
        <Button disabled={disabled || busy || !dirty} onClick={() => onSave({ ...page, style, accent, form_fields: fields })}>
          {busy ? t("common.saving") : t("pagebrief.saveLook")}
        </Button>
        <span className="text-xs text-muted">{t("pagebrief.free")}</span>
      </div>
    </div>
  );
}
