import {
  ArrowRight,
  Building2,
  ChevronDown,
  GraduationCap,
  Landmark,
  Languages,
  Laptop,
  Megaphone,
  Mic,
  MicOff,
  PhoneIncoming,
  ShoppingBag,
  Stethoscope,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router";

import { LANGUAGE_LABELS, type LanguageCode } from "../../api/agents";
import type { BuildMode } from "../../api/agentBuilder";
import { useAuth } from "../../auth/AuthProvider";
import { cn, ConfirmDialog } from "../../components/kit";
import { useDictation } from "../../lib/dictation";
import { firstName } from "../../lib/names";
import { loadBrief, saveBrief, speechLang } from "./builderBrief";

const LANGS = Object.keys(LANGUAGE_LABELS) as LanguageCode[];

interface Template {
  key: string;
  icon: LucideIcon;
  language: LanguageCode;
}

const TEMPLATES: Template[] = [
  { key: "realEstate", icon: Building2, language: "te-IN" },
  { key: "education", icon: GraduationCap, language: "te-IN" },
  { key: "bfsi", icon: Landmark, language: "hi-IN" },
  { key: "clinic", icon: Stethoscope, language: "en-IN" },
  { key: "d2c", icon: ShoppingBag, language: "hi-IN" },
  { key: "itServices", icon: Laptop, language: "te-IN" },
];

const MODES: { key: BuildMode; icon: LucideIcon }[] = [
  { key: "bulk", icon: Megaphone },
  { key: "instant", icon: Zap },
  { key: "inbound", icon: PhoneIncoming },
];

/** The empty box "types" example jobs, so a first-time user sees what to write. */
function useTypingHint(examples: string[], active: boolean) {
  const [text, setText] = useState("");
  const [still] = useState(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);
  useEffect(() => {
    if (!active || still || examples.length === 0) return;
    let ex = 0;
    let pos = 0;
    let deleting = false;
    let timer = 0;
    const step = () => {
      const full = examples[ex % examples.length] ?? "";
      if (!deleting) {
        pos += 1;
        setText(full.slice(0, pos));
        if (pos >= full.length) {
          deleting = true;
          timer = window.setTimeout(step, 2200);
          return;
        }
        timer = window.setTimeout(step, 34);
      } else {
        pos -= 3;
        setText(full.slice(0, Math.max(0, pos)));
        if (pos <= 0) {
          deleting = false;
          ex += 1;
          pos = 0;
          timer = window.setTimeout(step, 400);
          return;
        }
        timer = window.setTimeout(step, 16);
      }
    };
    timer = window.setTimeout(step, 600);
    return () => window.clearTimeout(timer);
  }, [examples, active, still]);
  return still ? (examples[0] ?? "") : text;
}

/** Home: describe an agent in a few words; the builder asks five quick questions and writes it. */
export function AgentBuilderHero({ first }: { first: boolean }) {
  const { t, i18n } = useTranslation();
  const { me } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const saved = loadBrief();
  const [brief, setBrief] = useState(saved?.brief ?? "");
  const [language, setLanguage] = useState<LanguageCode>(saved?.language ?? "en-IN");
  const [natural, setNatural] = useState(saved?.natural_spoken ?? true);
  const [mode, setMode] = useState<BuildMode>("bulk");
  const [focused, setFocused] = useState(false);
  const [asking, setAsking] = useState<Template | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const dictation = useDictation(speechLang(i18n.language), (text) => setBrief((b) => (b ? `${b} ${text}` : text)));
  const person = firstName(me?.user.full_name);
  const ready = brief.trim().length >= 3;
  const [examples] = useState(() => TEMPLATES.map((tp) => t(`builder.templates.${tp.key}.brief`)));
  const hint = useTypingHint(examples, !brief && !focused);

  // "New agent" in the sidebar (and the tour's last step) land here with ?build=1.
  const wantsFocus = params.get("build") === "1";
  useEffect(() => {
    if (!wantsFocus) return;
    box.current?.focus();
    box.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    setParams(
      (p) => {
        p.delete("build");
        return p;
      },
      { replace: true },
    );
  }, [wantsFocus, setParams]);

  const go = () => {
    if (!ready) return;
    saveBrief({ brief: brief.trim(), language, natural_spoken: natural, mode });
    navigate("/agents/build");
  };

  const title = person
    ? t(first ? "builder.hero.titleFirstName" : "builder.hero.titleName", { name: person })
    : t(first ? "builder.hero.titleFirst" : "builder.hero.title");

  const fill = (tp: Template) => {
    setAsking(null);
    setBrief(t(`builder.templates.${tp.key}.brief`));
    setLanguage(tp.language);
    box.current?.focus();
    box.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  };
  // Another template may go at once; the person's own words only when they say so.
  const pick = (tp: Template) => (brief.trim() && !examples.includes(brief) ? setAsking(tp) : fill(tp));
  const pill = "inline-flex h-10 items-center gap-2 rounded-full border border-white/15 bg-white/[0.06] px-3.5 text-sm text-white/85 hover:bg-white/10";

  return (
    <section aria-labelledby={`${id}-title`}>
      <ConfirmDialog
        open={asking !== null}
        onClose={() => setAsking(null)}
        onConfirm={() => asking && fill(asking)}
        title={t("builder.templates.replaceTitle")}
        confirmLabel={t("builder.templates.replace")}
      >
        {t("builder.templates.replaceBody")}
      </ConfirmDialog>
      <div data-tour="hero" className={cn("vk-hero rounded-[20px] text-white ring-1 ring-white/10 shadow-pop", first ? "p-5 sm:p-8" : "p-5 sm:p-6")}>
        <h2 id={`${id}-title`} className={cn("font-semibold", first ? "text-2xl sm:text-[28px]" : "text-xl")}>
          {title}
        </h2>
        {first && <p className="mt-2 max-w-2xl text-white/70">{t("builder.hero.subtitle")}</p>}

        <fieldset className={first ? "mt-6" : "mt-4"} data-tour="modes">
          <legend className="sr-only">{t("builder.hero.modeLabel")}</legend>
          <div className={cn("gap-2", first ? "grid sm:grid-cols-3" : "flex flex-wrap")}>
            {MODES.map(({ key, icon: Icon }) => {
              const on = mode === key;
              return (
                <label
                  key={key}
                  title={first ? undefined : t(`builder.mode.${key}Body`)}
                  className={cn(
                    "relative flex cursor-pointer items-center border text-sm transition-colors has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-white",
                    first ? "gap-3 rounded-2xl p-3" : "h-9 gap-2 rounded-full px-3.5",
                    on
                      ? "border-[var(--vk-hero-accent)] bg-[color-mix(in_srgb,var(--vk-hero-accent)_16%,transparent)] text-white"
                      : "border-white/15 text-white/75 hover:border-white/35 hover:text-white",
                  )}
                >
                  <input type="radio" name={`${id}-mode`} value={key} checked={on} onChange={() => setMode(key)} className="sr-only" />
                  <Icon className={cn("shrink-0", first ? "mx-1 size-5" : "size-4", on && "text-[var(--vk-hero-accent)]")} aria-hidden />
                  <span className="min-w-0">
                    <span className="block font-semibold">{t(`builder.mode.${key}`)}</span>
                    {first && <span className="block text-[13px] text-white/65">{t(`builder.mode.${key}Body`)}</span>}
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>

        <div className="mt-3 rounded-2xl border border-white/15 bg-black/20 p-4 transition-colors focus-within:border-white/40">
          <label htmlFor={`${id}-brief`} className="sr-only">
            {t("builder.hero.label")}
          </label>
          <textarea
            id={`${id}-brief`}
            ref={box}
            value={brief}
            maxLength={2000}
            rows={first ? 4 : 2}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            onChange={(e) => setBrief(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) go();
            }}
            placeholder={brief || focused ? t("builder.hero.placeholder") : `${hint}|`}
            className={cn(
              "block w-full resize-none bg-transparent text-[16px] leading-relaxed text-white outline-none placeholder:text-white/55",
              brief && "max-h-72 [field-sizing:content]",
              first ? "min-h-[104px]" : "min-h-[54px]",
            )}
          />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className={cn(pill, "relative pr-0 pl-3.5")}>
              <Languages className="size-4 shrink-0" aria-hidden />
              <select
                aria-label={t("builder.hero.language")}
                value={language}
                onChange={(e) => setLanguage(e.target.value as LanguageCode)}
                className="h-full cursor-pointer appearance-none rounded-r-full bg-transparent pr-9 [field-sizing:content] focus-visible:outline-white [&>option]:text-[#16151b]"
              >
                {LANGS.map((l) => (
                  <option key={l} value={l}>
                    {t(`languages.${l}`)}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-3 size-4" aria-hidden />
            </span>
            <label className={cn(pill, "cursor-pointer")}>
              <input
                type="checkbox"
                checked={natural}
                onChange={(e) => setNatural(e.target.checked)}
                className="size-4 accent-[var(--vk-hero-accent)]"
              />
              {t("builder.hero.natural")}
            </label>
            <span className="ml-auto flex items-center gap-2">
              {dictation.supported && (
                <button
                  type="button"
                  aria-pressed={dictation.listening}
                  aria-label={dictation.listening ? t("builder.hero.stopMic") : t("builder.hero.speak")}
                  title={dictation.listening ? t("builder.hero.stopMic") : t("builder.hero.speak")}
                  onClick={dictation.toggle}
                  className={cn(
                    "grid size-10 place-items-center rounded-full border transition-colors",
                    dictation.listening
                      ? "animate-pulse border-[var(--vk-hero-accent)] bg-[var(--vk-hero-accent)]/20 text-white"
                      : "border-white/15 bg-white/[0.06] text-white/85 hover:bg-white/10",
                  )}
                >
                  {dictation.listening ? <MicOff className="size-[18px]" aria-hidden /> : <Mic className="size-[18px]" aria-hidden />}
                </button>
              )}
              <button
                type="button"
                disabled={!ready}
                onClick={go}
                className="inline-flex h-10 items-center gap-2 rounded-full bg-[var(--vk-hero-btn,var(--vk-accent))] px-5 text-sm font-semibold text-[var(--vk-hero-btn-ink,var(--vk-accent-ink))] transition hover:brightness-110 focus-visible:outline-white disabled:cursor-not-allowed disabled:bg-white/15 disabled:text-white/60"
              >
                {t("builder.hero.continue")}
                <ArrowRight className="size-4" aria-hidden />
              </button>
            </span>
          </div>
        </div>
        {dictation.error && <p className="mt-2 text-sm text-[#ffb4ab]">{t("builder.hero.micError")}</p>}

        {!first && (
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="mr-1 text-white/65">{t("builder.hero.templates")}:</span>
            {TEMPLATES.map((tp) => (
              <button
                key={tp.key}
                type="button"
                onClick={() => pick(tp)}
                className="inline-flex h-8 items-center gap-1.5 rounded-full bg-white/[0.08] px-2.5 text-[13px] text-white/85 hover:bg-white/[0.16] hover:text-white"
              >
                <tp.icon className="size-3.5" aria-hidden />
                {t(`builder.templates.${tp.key}.title`)}
              </button>
            ))}
          </div>
        )}
      </div>

      {first && (
        <>
          <h2 className="mt-10 text-lg font-semibold">{t("builder.templates.title")}</h2>
          <p className="mt-0.5 mb-4 text-sm text-muted">{t("builder.templates.hint")}</p>
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {TEMPLATES.map((tp) => (
              <li key={tp.key}>
                <button
                  type="button"
                  onClick={() => pick(tp)}
                  className="flex h-full w-full items-start gap-4 rounded-card border border-line bg-surface p-4 text-left shadow-card transition-colors hover:border-accent/50 hover:bg-accent-soft/40"
                >
                  <span className="grid size-11 shrink-0 place-items-center rounded-control bg-accent-soft text-accent">
                    <tp.icon className="size-5" aria-hidden />
                  </span>
                  <span className="min-w-0">
                    <span className="block font-semibold">{t(`builder.templates.${tp.key}.title`)}</span>
                    <span className="mt-0.5 block text-sm text-muted">{t(`builder.templates.${tp.key}.body`)}</span>
                    <span className="mt-1.5 block text-[13px] text-muted">{t(`languages.${tp.language}`)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
