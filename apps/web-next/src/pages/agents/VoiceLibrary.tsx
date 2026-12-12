import { CircleCheck, Pause, Play, Search, Star } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import type {
  AgentConfig,
  Catalog,
  LanguageCode,
  VoiceCategory,
  VoiceDetail,
} from "../../api/agents";
import { cn, Select, Switch } from "../../components/kit";
import { playOrStop, stopPreview, usePreview, voiceSampleUrl } from "./samples";

const CATEGORIES: VoiceCategory[] = ["conversation", "service", "calling", "narration"];
const FAVOURITES_KEY = "vk.voiceFavourites";

function readFavourites(): string[] {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(FAVOURITES_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

interface Props {
  config: AgentConfig;
  set: (patch: Partial<AgentConfig>) => void;
  catalog: Catalog;
  disabled?: boolean;
}

/** The voice the agent uses for a language: the one set, else the catalog default. */
export function chosenVoice(config: AgentConfig, catalog: Catalog, code: LanguageCode): string {
  return config.voices[code] ?? catalog.voices[config.providers.tts.model]?.[code]?.[0] ?? "";
}

/** Voice ids that may speak every one of these languages (the api checks the same list). */
export function voicesForAll(catalog: Catalog, model: string, langs: LanguageCode[]): string[] {
  const byLang = catalog.voices[model] ?? {};
  return Object.keys(catalog.voice_details?.[model] ?? {}).filter((id) =>
    langs.every((l) => byLang[l]?.includes(id)),
  );
}

export function VoiceLibrary({ config, set, catalog, disabled }: Props) {
  const { t } = useTranslation();
  const lang = (code: string) => t(`languages.${code}`, { defaultValue: code });
  const model = config.providers.tts.model;
  const details = catalog.voice_details?.[model] ?? {};
  const langs = config.languages;

  const current = langs.map((l) => chosenVoice(config, catalog, l));
  const allSame = current.every((id) => id === current[0]);
  const shared = voicesForAll(catalog, model, langs);

  const [wantDifferent, setWantDifferent] = useState(!allSame);
  const different = langs.length > 1 && (wantDifferent || !allSame);
  const [target, setTarget] = useState<LanguageCode>(langs[0] ?? "en-IN");
  const activeTarget = langs.includes(target) ? target : (langs[0] ?? "en-IN");
  const needed = different ? [activeTarget] : langs;

  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [gender, setGender] = useState("");
  const [favourites, setFavourites] = useState(readFavourites);
  useEffect(() => () => stopPreview(), []);

  const toggleFavourite = (id: string) => {
    const next = favourites.includes(id) ? favourites.filter((f) => f !== id) : [...favourites, id];
    setFavourites(next);
    localStorage.setItem(FAVOURITES_KEY, JSON.stringify(next));
  };

  const q = query.trim().toLowerCase();
  const matches = voicesForAll(catalog, model, needed)
    .map((id) => [id, details[id]] as const)
    .filter((e): e is readonly [string, VoiceDetail] => Boolean(e[1]))
    .filter(([, d]) => !category || d.category === category)
    .filter(([, d]) => !gender || d.gender === gender)
    .filter(
      ([id, d]) =>
        !q ||
        [d.name, d.style, lang(d.native), t(`agent.f.bestFor.${d.category}`), id]
          .join(" ")
          .toLowerCase()
          .includes(q),
    )
    // Favourites first, then voices made for the language they will speak.
    .sort(
      ([a, da], [b, db]) =>
        Number(!favourites.includes(a)) - Number(!favourites.includes(b)) ||
        Number(!needed.includes(da.native)) - Number(!needed.includes(db.native)),
    );
  const recommended = matches.filter(([, d]) => d.recommended);
  const more = matches.filter(([, d]) => !d.recommended);
  const selectedId = different ? current[langs.indexOf(activeTarget)] : allSame ? current[0] : "";

  const pick = (id: string) =>
    set({
      voices: different
        ? { ...config.voices, [activeTarget]: id }
        : Object.fromEntries(langs.map((l) => [l, id])),
    });

  /** Back to one voice: keep the first language's voice if it speaks them all. */
  const backToOneVoice = () => {
    const keep = shared.includes(current[0] ?? "")
      ? current[0]
      : (shared.find((id) => details[id]?.recommended) ?? shared[0]);
    if (!keep) return;
    set({ voices: Object.fromEntries(langs.map((l) => [l, keep])) });
    setWantDifferent(false);
  };
  const chooseFor = (value: string) => {
    if (!value) {
      backToOneVoice();
      return;
    }
    setWantDifferent(true);
    setTarget(value as LanguageCode);
  };

  const filtered = Boolean(query || category || gender);
  const column = (title: string, hint: string, rows: typeof matches) => (
    <section className="flex min-w-0 flex-col rounded-card border border-line bg-surface-2/40">
      <header className="flex items-baseline gap-2 px-4 pt-3 pb-2">
        <h4 className="text-sm font-semibold">{title}</h4>
        <span className="text-xs text-muted tabular-nums">{rows.length}</span>
        <span className="truncate text-xs text-muted">· {hint}</span>
      </header>
      {rows.length ? (
        <ul
          role="radiogroup"
          aria-label={title}
          className="flex max-h-[min(560px,60vh)] flex-col gap-2 overflow-y-auto px-3 pb-3"
        >
          {rows.map(([id, d]) => (
            <VoiceRow
              key={id}
              id={id}
              d={d}
              selected={selectedId === id}
              favourite={favourites.includes(id)}
              usedFor={different ? langs.filter((_, i) => current[i] === id) : []}
              disabled={disabled}
              onPick={() => pick(id)}
              onFavourite={() => toggleFavourite(id)}
            />
          ))}
        </ul>
      ) : (
        <p className="px-4 pt-2 pb-6 text-xs text-muted">{t("agent.f.noVoicesMatch")}</p>
      )}
    </section>
  );

  return (
    <div className="flex flex-col">
      <div className="grid grid-cols-1 gap-2 border-b border-line px-5 py-4 @md:grid-cols-2 @4xl:grid-cols-[minmax(0,1.5fr)_repeat(3,minmax(0,1fr))]">
        <label className="flex h-10 min-w-0 items-center gap-2 rounded-control border border-line bg-surface px-3 shadow-card focus-within:border-accent @md:col-span-2 @4xl:col-span-1">
          <Search className="size-4 shrink-0 text-muted" aria-hidden />
          <input
            type="search"
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted"
            placeholder={t("agent.f.searchVoice")}
            aria-label={t("agent.f.searchVoice")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        {langs.length > 1 ? (
          <Select
            aria-label={t("agent.f.choosingFor")}
            active
            value={different ? activeTarget : ""}
            disabled={disabled}
            onChange={(e) => chooseFor(e.target.value)}
          >
            <option value="" disabled={!shared.length}>
              {t("agent.f.allLanguages")}
            </option>
            {langs.map((l) => (
              <option key={l} value={l}>
                {t("agent.f.voiceForLang", { lang: lang(l) })}
              </option>
            ))}
          </Select>
        ) : (
          <Select aria-label={t("agent.f.choosingFor")} active disabled value="">
            <option value="">{lang(langs[0] ?? "en-IN")}</option>
          </Select>
        )}
        <Select
          aria-label={t("agent.f.useFilter")}
          active={Boolean(category)}
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">{t("agent.f.anyUse")}</option>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {t(`agent.f.voiceTabs.${c}`)}
            </option>
          ))}
        </Select>
        <Select
          aria-label={t("agent.f.gender")}
          active={Boolean(gender)}
          value={gender}
          onChange={(e) => setGender(e.target.value)}
        >
          <option value="">{t("agent.f.anyGender")}</option>
          <option value="female">{t("agent.f.genders.female")}</option>
          <option value="male">{t("agent.f.genders.male")}</option>
        </Select>
      </div>

      <div className="flex flex-col gap-3 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-accent/30 bg-accent-soft/60 px-3 py-2 text-sm font-medium text-accent">
          <span className="flex items-center gap-2">
            <CircleCheck className="size-4" aria-hidden />
            {t("agent.f.speaksBanner", { langs: needed.map(lang).join(", ") })}
          </span>
          {filtered && (
            <button
              type="button"
              className="text-xs hover:underline"
              onClick={() => {
                setQuery("");
                setCategory("");
                setGender("");
              }}
            >
              {t("agent.f.clearFilters")}
            </button>
          )}
        </div>

        <div className="grid gap-3 @3xl:grid-cols-2">
          {column(t("agent.f.recommendedVoices"), t("agent.f.recommendedHint"), recommended)}
          {column(t("agent.f.moreVoices"), t("agent.f.moreVoicesHint"), more)}
        </div>
      </div>

      {langs.length > 1 && (
        <div className="border-t border-line px-5 py-4">
          <Switch
            label={t("agent.f.differentVoices")}
            checked={different}
            disabled={disabled || (different && !shared.length)}
            onChange={(on) => (on ? setWantDifferent(true) : backToOneVoice())}
          />
          <p className="mt-1.5 text-xs text-muted">
            {different && !shared.length
              ? t("agent.f.differentForced", { langs: langs.map(lang).join(", ") })
              : t("agent.f.differentVoicesHint")}
          </p>
          {different && (
            <ul className="mt-3 grid gap-2 @md:grid-cols-2 @3xl:grid-cols-3">
              {langs.map((l, i) => {
                const d = details[current[i] ?? ""];
                const on = l === activeTarget;
                return (
                  <li key={l}>
                    <button
                      type="button"
                      onClick={() => setTarget(l)}
                      aria-pressed={on}
                      className={cn(
                        "flex w-full items-center justify-between gap-3 rounded-control border px-3 py-2 text-left text-sm transition-colors",
                        on ? "border-accent bg-accent-soft/50" : "border-line hover:border-muted/50",
                      )}
                    >
                      <span className="font-medium">{lang(l)}</span>
                      <span className="truncate text-xs text-muted">
                        {d ? `${d.name} · ${d.style}` : t("agent.f.noVoice")}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function VoiceRow({
  id,
  d,
  selected,
  favourite,
  usedFor,
  disabled,
  onPick,
  onFavourite,
}: {
  id: string;
  d: VoiceDetail;
  selected: boolean;
  favourite: boolean;
  usedFor: LanguageCode[];
  disabled?: boolean;
  onPick: () => void;
  onFavourite: () => void;
}) {
  const { t } = useTranslation();
  const lang = (code: string) => t(`languages.${code}`, { defaultValue: code });
  return (
    <li
      className={cn(
        "flex items-center gap-3 rounded-card border bg-surface px-3 py-2.5 transition-colors",
        selected ? "border-accent bg-accent-soft/30 shadow-card" : "border-line hover:border-muted/50",
      )}
    >
      <PreviewButton url={voiceSampleUrl(id)} label={t("agent.f.playSample", { name: d.name })} />
      <button
        type="button"
        role="radio"
        aria-checked={selected}
        disabled={disabled}
        onClick={onPick}
        className="min-w-0 flex-1 text-left disabled:cursor-default"
      >
        <span className="flex flex-wrap items-center gap-1.5">
          <span className="font-display text-[16px] leading-tight font-semibold">{d.name}</span>
          <span
            className={cn(
              "rounded px-1.5 py-px text-[10px] font-semibold",
              d.gender === "female" ? "bg-hot/10 text-hot" : "bg-accent-soft text-accent",
            )}
          >
            {t(`agent.f.genders.${d.gender}`)}
          </span>
          <span className="rounded bg-surface-2 px-1.5 py-px text-[10px] font-medium text-muted capitalize">
            {d.style}
          </span>
        </span>
        <span className="mt-0.5 block truncate text-xs text-muted">
          {t("agent.f.voiceSubtitle", {
            lang: lang(d.native),
            use: t(`agent.f.bestFor.${d.category}`),
          })}
        </span>
        <span className="mt-1 block text-[10px] text-muted">
          {t("agent.f.speaks")}: {d.speaks.map(lang).join(" · ")}
        </span>
        {usedFor.length > 0 && (
          <span className="mt-1 block text-[11px] font-medium text-accent">
            {t("agent.f.usedFor", { langs: usedFor.map(lang).join(", ") })}
          </span>
        )}
      </button>
      <button
        type="button"
        onClick={onFavourite}
        aria-pressed={favourite}
        aria-label={t(favourite ? "agent.f.unfavourite" : "agent.f.favourite", { name: d.name })}
        className="grid size-8 shrink-0 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-ink"
      >
        <Star
          className={cn("size-4", favourite && "text-hot")}
          fill={favourite ? "currentColor" : "none"}
          aria-hidden
        />
      </button>
      <span
        aria-hidden
        className={cn(
          "grid size-6 shrink-0 place-items-center rounded-full border transition-colors",
          selected ? "border-accent bg-accent text-accent-ink" : "border-line",
        )}
      >
        {selected && <CircleCheck className="size-4" />}
      </span>
    </li>
  );
}

/** Round play button for a preview; a dimmed, disabled one when the file is not there yet. */
export function PreviewButton({ url, label }: { url: string; label: string }) {
  const { t } = useTranslation();
  const { available, playing } = usePreview(url);
  return (
    <button
      type="button"
      onClick={() => playOrStop(url)}
      disabled={!available}
      title={available === false ? t("agent.f.noSample") : undefined}
      aria-label={available === false ? t("agent.f.noSample") : playing ? t("agent.f.stopSample") : label}
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-full border transition-colors",
        playing
          ? "border-accent bg-accent text-accent-ink"
          : "border-accent/40 text-accent hover:bg-accent-soft",
        "disabled:cursor-not-allowed disabled:border-line disabled:text-muted/50 disabled:hover:bg-transparent",
      )}
    >
      {playing ? (
        <Pause className="size-4" aria-hidden />
      ) : (
        <Play className="size-4 translate-x-px" aria-hidden />
      )}
    </button>
  );
}
