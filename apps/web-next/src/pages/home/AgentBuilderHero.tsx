import {
  ArrowRight,
  Building2,
  ChevronDown,
  GraduationCap,
  Landmark,
  LayoutGrid,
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

import type { LanguageCode } from "../../api/agents";
import type { BuildMode } from "../../api/agentBuilder";
import { useAuth } from "../../auth/AuthProvider";
import { cn } from "../../components/kit";
import { useDictation } from "../../lib/dictation";
import { loadBrief, saveBrief, speechLang } from "./builderBrief";

const LANGS: LanguageCode[] = ["en-IN", "te-IN", "hi-IN", "ta-IN", "kn-IN", "ml-IN"];

interface Template {
  key: string;
  icon: LucideIcon;
  language: LanguageCode;
  /** Two colours for the card's cover. */
  cover: [string, string];
}

const TEMPLATES: Template[] = [
  { key: "realEstate", icon: Building2, language: "te-IN", cover: ["#dbeafe", "#a7c8f5"] },
  { key: "education", icon: GraduationCap, language: "te-IN", cover: ["#fde7d4", "#f6b98d"] },
  { key: "bfsi", icon: Landmark, language: "hi-IN", cover: ["#e6defd", "#b9a5f7"] },
  { key: "clinic", icon: Stethoscope, language: "en-IN", cover: ["#d9f2e6", "#97d8b7"] },
  { key: "d2c", icon: ShoppingBag, language: "hi-IN", cover: ["#fde2ea", "#f3a5bd"] },
  { key: "itServices", icon: Laptop, language: "te-IN", cover: ["#dff3f7", "#93d0de"] },
];

const MODES: { key: BuildMode; icon: LucideIcon; ready: boolean }[] = [
  { key: "bulk", icon: Megaphone, ready: true },
  { key: "instant", icon: Zap, ready: false },
  { key: "inbound", icon: PhoneIncoming, ready: false },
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
  const box = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const dictation = useDictation(speechLang(i18n.language), (text) => setBrief((b) => (b ? `${b} ${text}` : text)));
  const firstName = me?.user.full_name.split(" ")[0] ?? "";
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

  const title = firstName
    ? t(first ? "builder.hero.titleFirstName" : "builder.hero.titleName", { name: firstName })
    : t(first ? "builder.hero.titleFirst" : "builder.hero.title");

  return (
    <section aria-labelledby={`${id}-title`} className="mb-14">
      <div data-tour="hero" className="rounded-[26px] bg-accent-soft/70 p-2 ring-1 ring-accent/15">
        <div className="vk-hero rounded-[20px] p-5 text-white shadow-pop sm:p-7">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h2 id={`${id}-title`} className="text-xl font-semibold sm:text-[24px]">
              {title}
            </h2>
            <label className="relative inline-flex items-center text-xl sm:text-[24px]">
              <span className="text-white/45">{t("builder.hero.in")}&nbsp;</span>
              <select
                aria-label={t("builder.hero.language")}
                value={language}
                onChange={(e) => setLanguage(e.target.value as LanguageCode)}
                className="cursor-pointer appearance-none rounded-control bg-transparent pr-6 font-semibold text-[#c4b2ff] focus-visible:outline-2 focus-visible:outline-white/60 [&>option]:text-[#16151b]"
              >
                {LANGS.map((l) => (
                  <option key={l} value={l}>
                    {t(`languages.${l}`)}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-0 size-4 text-[#c4b2ff]" aria-hidden />
            </label>
            <label className="ml-auto inline-flex cursor-pointer items-center gap-2 text-sm text-white/85 sm:ml-3">
              <input
                type="checkbox"
                checked={natural}
                onChange={(e) => setNatural(e.target.checked)}
                className="size-4 accent-white"
              />
              {t("builder.hero.natural")}
            </label>
          </div>

          <div className="mt-5 rounded-2xl border border-white/10 bg-white/[0.045] p-4 transition-colors focus-within:border-white/25 focus-within:bg-white/[0.07]">
            <label htmlFor={`${id}-brief`} className="sr-only">
              {t("builder.hero.label")}
            </label>
            <textarea
              id={`${id}-brief`}
              ref={box}
              value={brief}
              maxLength={2000}
              rows={4}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
              onChange={(e) => setBrief(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) go();
              }}
              placeholder={brief || focused ? t("builder.hero.placeholder") : `${hint}|`}
              className="block min-h-[104px] w-full resize-none bg-transparent text-[16px] leading-relaxed text-white outline-none placeholder:text-white/45"
            />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => document.getElementById(`${id}-templates`)?.scrollIntoView({ behavior: "smooth" })}
                className="inline-flex h-10 items-center gap-2 rounded-xl border border-white/12 bg-white/[0.06] px-3.5 text-sm text-white/85 hover:bg-white/10"
              >
                <LayoutGrid className="size-4" aria-hidden />
                {t("builder.hero.templates")}
              </button>
              <span className="ml-auto" />
              {dictation.supported && (
                <button
                  type="button"
                  aria-pressed={dictation.listening}
                  aria-label={dictation.listening ? t("builder.hero.stopMic") : t("builder.hero.speak")}
                  title={dictation.listening ? t("builder.hero.stopMic") : t("builder.hero.speak")}
                  onClick={dictation.toggle}
                  className={cn(
                    "grid size-11 place-items-center rounded-full border transition-colors",
                    dictation.listening
                      ? "animate-pulse border-[#c4b2ff] bg-[#c4b2ff]/20 text-white"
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
                className="inline-flex h-11 items-center gap-2 rounded-full bg-white px-5 text-[15px] font-semibold text-[#16151b] shadow-[0_6px_24px_rgb(166_140_255/0.35)] transition-all hover:bg-white/90 disabled:bg-white/55 disabled:shadow-none"
              >
                {t("builder.hero.continue")}
                <ArrowRight className="size-4" aria-hidden />
              </button>
            </div>
          </div>
          {dictation.error && <p className="mt-2 text-sm text-[#ffb4ab]">{t("builder.hero.micError")}</p>}

          <fieldset className="mt-4" data-tour="modes">
            <legend className="sr-only">{t("builder.hero.modeLabel")}</legend>
            <div className="grid gap-2.5 sm:grid-cols-3">
              {MODES.map(({ key, icon: Icon, ready: available }) => {
                const on = mode === key;
                return (
                  <label
                    key={key}
                    className={cn(
                      "flex items-center gap-3 rounded-2xl border p-3 text-sm transition-colors",
                      on ? "border-[#a68cff]/70 bg-white/[0.09]" : "border-white/10 bg-white/[0.03]",
                      available ? "cursor-pointer hover:border-white/30" : "cursor-not-allowed opacity-55",
                    )}
                  >
                    <input
                      type="radio"
                      name={`${id}-mode`}
                      value={key}
                      checked={on}
                      disabled={!available}
                      onChange={() => setMode(key)}
                      className="sr-only"
                    />
                    <span
                      className={cn(
                        "grid size-10 shrink-0 place-items-center rounded-xl",
                        on ? "bg-white text-[#2a1950]" : "bg-white/[0.08] text-white/80",
                      )}
                    >
                      <Icon className="size-[18px]" aria-hidden />
                    </span>
                    <span className="min-w-0">
                      <span className="block font-semibold text-white">{t(`builder.mode.${key}`)}</span>
                      <span className="block truncate text-[13px] text-white/60">
                        {available ? t(`builder.mode.${key}Body`) : t("builder.mode.soon")}
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        </div>
      </div>

      <div className="mt-12 mb-4 flex items-end justify-between gap-3">
        <h2 id={`${id}-templates`} className="text-xl font-semibold">
          {t("builder.templates.title")}
        </h2>
        <p className="hidden text-sm text-muted sm:block">{t("builder.templates.hint")}</p>
      </div>
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {TEMPLATES.map(({ key, icon: Icon, language: lang, cover }) => (
          <li key={key}>
            <button
              type="button"
              onClick={() => {
                setBrief(t(`builder.templates.${key}.brief`));
                setLanguage(lang);
                box.current?.focus();
                box.current?.scrollIntoView({ behavior: "smooth", block: "center" });
              }}
              className="group flex h-full w-full flex-col overflow-hidden rounded-[18px] border border-line bg-surface text-left shadow-card transition-all hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-pop"
            >
              <span
                aria-hidden
                className="relative block h-32 overflow-hidden"
                style={{ background: `linear-gradient(135deg, ${cover[0]}, ${cover[1]})` }}
              >
                <span className="absolute -right-6 -bottom-8 text-white/55 transition-transform duration-300 group-hover:scale-105">
                  <Icon className="size-40" strokeWidth={1} />
                </span>
                <span className="absolute top-3 left-3 grid size-9 place-items-center rounded-xl bg-white/90 text-[#16151b] shadow-card">
                  <Icon className="size-[18px]" strokeWidth={1.75} />
                </span>
                <span className="absolute right-3 top-3 rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-medium text-[#16151b]">
                  {t(`languages.${lang}`)}
                </span>
                <span className="absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-[var(--vk-surface)] to-transparent opacity-90" />
              </span>
              <span className="flex flex-1 flex-col gap-1 px-5 pt-2 pb-5">
                <span className="text-[17px] font-semibold">{t(`builder.templates.${key}.title`)}</span>
                <span className="text-sm text-muted">{t(`builder.templates.${key}.body`)}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
