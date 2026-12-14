/** Lead page builder for instant leads: a short brief about the business (3 steps: business,
 * look, form fields), then AI writes the page. After that, the look and the form fields can be
 * changed at no cost (LookAndForm). */
import { ArrowLeft, ArrowRight, Check, Loader2, Lock, Sparkles } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { FormField, LeadPage, PageBrief, PageStyle } from "../../api/instant";
import { Button, Field, Input, Switch, Textarea, cn } from "../../components/kit";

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
            <span aria-hidden className="block h-24 p-2.5" style={{ background: sw.bg }}>
              <span className="block h-2 w-10 rounded-full" style={{ background: color }} />
              <span
                className="mt-2 block text-[13px] leading-tight font-extrabold"
                style={{ color: sw.ink, fontFamily: sw.serif ? "Georgia,serif" : undefined }}
              >
                {t(`pagebrief.styles.${s}.sample`)}
              </span>
              <span className="mt-2 flex gap-1.5">
                <span className="block h-6 flex-1 border border-black/5" style={{ background: sw.card, borderRadius: sw.radius }} />
                <span className="block h-6 w-8" style={{ background: color, borderRadius: 999 }} />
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

function StepDots({ step }: { step: number }) {
  const { t } = useTranslation();
  const names = [t("pagebrief.stepBusiness"), t("pagebrief.stepLook"), t("pagebrief.stepForm")];
  return (
    <ol className="flex flex-wrap items-center gap-2 text-xs">
      {names.map((n, i) => (
        <li key={n} className="flex items-center gap-2">
          <span
            className={cn(
              "grid size-6 place-items-center rounded-full font-semibold",
              i < step ? "bg-accent text-white" : i === step ? "bg-accent-soft text-accent ring-1 ring-accent" : "bg-surface-2 text-muted",
            )}
          >
            {i < step ? <Check className="size-3.5" aria-hidden /> : i + 1}
          </span>
          <span className={cn("font-medium", i === step ? "text-ink" : "text-muted")}>{n}</span>
          {i < names.length - 1 && <span aria-hidden className="h-px w-6 bg-line" />}
        </li>
      ))}
    </ol>
  );
}

/** The 3-step brief. `onBuild` gets the finished brief. */
export function BriefWizard({
  start,
  credits,
  busy,
  disabled,
  onBuild,
  footer,
}: {
  start: Partial<PageBrief>;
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

  return (
    <div className="flex flex-col gap-5 rounded-2xl border border-accent/30 bg-surface p-5 shadow-card sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-2 text-lg font-semibold">
            <Sparkles className="size-5 text-accent" aria-hidden />
            {t("pagebrief.title")}
          </p>
          <p className="mt-1 max-w-xl text-sm text-muted">{t("pagebrief.intro")}</p>
        </div>
        <StepDots step={step} />
      </div>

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

      {step === 1 && (
        <div className="flex flex-col gap-5">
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

      {step === 2 && (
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

      <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
        {step > 0 && (
          <Button variant="ghost" icon={<ArrowLeft className="size-4" aria-hidden />} disabled={busy} onClick={() => setStep(step - 1)}>
            {t("pagebrief.back")}
          </Button>
        )}
        {step < 2 ? (
          <Button
            icon={<ArrowRight className="size-4" aria-hidden />}
            disabled={step === 0 && !businessOk}
            onClick={() => setStep(step + 1)}
          >
            {t("pagebrief.next")}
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
