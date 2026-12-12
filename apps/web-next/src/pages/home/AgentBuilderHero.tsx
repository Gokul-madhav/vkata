import {
  ArrowRight,
  Building2,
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
import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import type { LanguageCode } from "../../api/agents";
import type { BuildMode } from "../../api/agentBuilder";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Checkbox, cn } from "../../components/kit";
import { useDictation } from "../../lib/dictation";
import { loadBrief, saveBrief, speechLang } from "./builderBrief";

const LANGS: LanguageCode[] = ["en-IN", "te-IN", "hi-IN", "ta-IN", "kn-IN", "ml-IN"];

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

const MODES: { key: BuildMode; icon: LucideIcon; ready: boolean }[] = [
  { key: "bulk", icon: Megaphone, ready: true },
  { key: "instant", icon: Zap, ready: false },
  { key: "inbound", icon: PhoneIncoming, ready: false },
];

/** Home: describe an agent in a few words; the builder asks five quick questions and writes it. */
export function AgentBuilderHero() {
  const { t, i18n } = useTranslation();
  const { me } = useAuth();
  const navigate = useNavigate();
  const saved = loadBrief();
  const [brief, setBrief] = useState(saved?.brief ?? "");
  const [language, setLanguage] = useState<LanguageCode>(saved?.language ?? "en-IN");
  const [natural, setNatural] = useState(saved?.natural_spoken ?? true);
  const [mode, setMode] = useState<BuildMode>("bulk");
  const box = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const dictation = useDictation(speechLang(i18n.language), (text) => setBrief((b) => (b ? `${b} ${text}` : text)));
  const firstName = me?.user.full_name.split(" ")[0] ?? "";
  const ready = brief.trim().length >= 3;

  const go = () => {
    if (!ready) return;
    saveBrief({ brief: brief.trim(), language, natural_spoken: natural, mode });
    navigate("/agents/build");
  };

  return (
    <section aria-labelledby={`${id}-title`} className="mb-10">
      <div className="rounded-[20px] border border-accent/30 bg-gradient-to-br from-accent-soft via-surface to-surface p-5 shadow-card sm:p-7">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h2 id={`${id}-title`} className="font-display text-xl font-semibold sm:text-2xl">
            {firstName ? t("builder.hero.titleName", { name: firstName }) : t("builder.hero.title")}
          </h2>
          <label className="inline-flex items-center gap-1 text-xl font-display text-accent sm:text-2xl">
            <span>{t("builder.hero.in")}</span>
            <select
              aria-label={t("builder.hero.language")}
              value={language}
              onChange={(e) => setLanguage(e.target.value as LanguageCode)}
              className="cursor-pointer rounded-control bg-transparent pr-1 font-semibold underline decoration-dotted underline-offset-4 focus-visible:outline-2 focus-visible:outline-accent"
            >
              {LANGS.map((l) => (
                <option key={l} value={l}>
                  {t(`languages.${l}`)}
                </option>
              ))}
            </select>
          </label>
          <div className="ml-auto">
            <Checkbox label={t("builder.hero.natural")} checked={natural} onChange={(e) => setNatural(e.target.checked)} />
          </div>
        </div>
        <p className="mt-1 text-sm text-muted">{t("builder.hero.subtitle")}</p>

        <div className="mt-4 rounded-card border border-line bg-surface p-3 focus-within:border-accent">
          <label htmlFor={`${id}-brief`} className="sr-only">
            {t("builder.hero.label")}
          </label>
          <textarea
            id={`${id}-brief`}
            ref={box}
            value={brief}
            maxLength={2000}
            rows={3}
            onChange={(e) => setBrief(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) go();
            }}
            placeholder={t("builder.hero.placeholder")}
            className="block w-full resize-y bg-transparent text-base leading-relaxed text-ink outline-none placeholder:text-muted"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              icon={<LayoutGrid className="size-4" aria-hidden />}
              onClick={() => document.getElementById(`${id}-templates`)?.scrollIntoView({ behavior: "smooth" })}
            >
              {t("builder.hero.templates")}
            </Button>
            <span className="ml-auto" />
            {dictation.supported && (
              <Button
                variant="secondary"
                size="sm"
                aria-pressed={dictation.listening}
                icon={dictation.listening ? <MicOff className="size-4" aria-hidden /> : <Mic className="size-4" aria-hidden />}
                onClick={dictation.toggle}
              >
                {dictation.listening ? t("builder.hero.stopMic") : t("builder.hero.speak")}
              </Button>
            )}
            <Button disabled={!ready} onClick={go} icon={<ArrowRight className="size-4" aria-hidden />}>
              {t("builder.hero.continue")}
            </Button>
          </div>
        </div>
        {dictation.error && <p className="mt-2 text-sm text-bad">{t("builder.hero.micError")}</p>}

        <fieldset className="mt-4">
          <legend className="sr-only">{t("builder.hero.modeLabel")}</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {MODES.map(({ key, icon: Icon, ready: available }) => (
              <label
                key={key}
                className={cn(
                  "flex items-start gap-3 rounded-card border p-3 text-sm",
                  mode === key ? "border-accent bg-accent-soft" : "border-line bg-surface",
                  available ? "cursor-pointer hover:border-accent" : "cursor-not-allowed opacity-60",
                )}
              >
                <input
                  type="radio"
                  name={`${id}-mode`}
                  value={key}
                  checked={mode === key}
                  disabled={!available}
                  onChange={() => setMode(key)}
                  className="sr-only"
                />
                <span className="grid size-8 shrink-0 place-items-center rounded-control bg-surface-2 text-accent">
                  <Icon className="size-4" aria-hidden />
                </span>
                <span>
                  <span className="block font-semibold">{t(`builder.mode.${key}`)}</span>
                  <span className="block text-muted">{available ? t(`builder.mode.${key}Body`) : t("builder.mode.soon")}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      </div>

      <h2 id={`${id}-templates`} className="mt-8 mb-3 font-display text-lg font-semibold">
        {t("builder.templates.title")}
      </h2>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {TEMPLATES.map(({ key, icon: Icon, language: lang }) => (
          <li key={key}>
            <button
              type="button"
              onClick={() => {
                setBrief(t(`builder.templates.${key}.brief`));
                setLanguage(lang);
                box.current?.focus();
                box.current?.scrollIntoView({ behavior: "smooth", block: "center" });
              }}
              className="flex h-full w-full flex-col items-start gap-2 rounded-card border border-line bg-surface p-4 text-left shadow-card transition-colors hover:border-accent"
            >
              <span className="grid size-9 place-items-center rounded-control bg-accent-soft text-accent">
                <Icon className="size-4" aria-hidden />
              </span>
              <span className="font-semibold">{t(`builder.templates.${key}.title`)}</span>
              <span className="text-sm text-muted">{t(`builder.templates.${key}.body`)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
