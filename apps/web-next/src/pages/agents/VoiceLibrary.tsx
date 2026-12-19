import { CircleCheck, Pause, Play, Search, Star, TriangleAlert, User, Users } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { AgentConfig, Catalog, LanguageCode, VoiceCategory, VoiceDetail } from "../../api/agents";
import { Button, cn, Notice, Select } from "../../components/kit";
import { recommendedVoices, suitability, voiceFit, weakLanguages } from "../../lib/voiceFit";
import { playOrStop, stopPreview, usePreview, voiceSampleUrl } from "./samples";

const CATEGORIES: VoiceCategory[] = ["conversation", "service", "calling", "narration", "media"];
/** Rows shown at first in "More voices": there are over 200. */
const PAGE = 12;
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

/** Pick the voice in two clear ways: one voice for every language, or one for each. Nothing is
 * blocked; when a voice wasn't made for a language the page says so and offers a better one. */
export function VoiceLibrary({ config, set, catalog, disabled }: Props) {
  const { t } = useTranslation();
  const lang = (code: string) => t(`languages.${code}`, { defaultValue: code });
  const names = (codes: string[]) => codes.map(lang).join(", ");
  const details = catalog.voice_details?.[config.providers.tts.model] ?? {};
  const langs = config.languages;

  const current = langs.map((l) => chosenVoice(config, catalog, l));
  const allSame = current.every((id) => id === current[0]);
  const [wantEach, setWantEach] = useState(!allSame);
  const each = langs.length > 1 && (wantEach || !allSame);
  const [target, setTarget] = useState<LanguageCode>(langs[0] ?? "en-IN");
  const active = langs.includes(target) ? target : (langs[0] ?? "en-IN");
  /** The languages the next pick is for. */
  const needed = each ? [active] : langs;
  const selectedId = each ? current[langs.indexOf(active)] : current[0];

  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [gender, setGender] = useState("");
  const [favourites, setFavourites] = useState(readFavourites);
  const [limit, setLimit] = useState(PAGE);
  useEffect(() => () => stopPreview(), []);

  const toggleFavourite = (id: string) => {
    const next = favourites.includes(id) ? favourites.filter((f) => f !== id) : [...favourites, id];
    setFavourites(next);
    try {
      localStorage.setItem(FAVOURITES_KEY, JSON.stringify(next));
    } catch {
      // storage blocked: the stars last until the page closes
    }
  };

  const oneForAll = (id: string) => {
    set({ voices: Object.fromEntries(langs.map((l) => [l, id])) });
    setWantEach(false);
  };
  const currentMap = () => Object.fromEntries(langs.map((l, i) => [l, current[i]]));
  const pick = (id: string) => (each ? set({ voices: { ...currentMap(), [active]: id } }) : oneForAll(id));

  const score = (id: string) => (details[id] ? suitability(details[id], langs) : -1);
  const bestOfCurrent = [...current].sort((a, b) => score(b) - score(a))[0] ?? "";

  // ---- advice: the languages whose voice wasn't made for them ----
  const weak = langs.filter((l, i) => {
    const d = details[current[i] ?? ""];
    return d && voiceFit(d, l) === "weak";
  });
  const weakCount = (id = "") => (details[id] ? weakLanguages(details[id], langs).length : Infinity);
  // Single voices that would do better than this one: the best of up to two different languages.
  const betterForAll = each
    ? []
    : recommendedVoices(details, langs)
        .filter((id, i, ids) => weakCount(id) < weakCount(selectedId) && ids.findIndex((o) => details[o]?.native === details[id]?.native) === i)
        .slice(0, 2);
  const separateVoices = () => {
    const voices: AgentConfig["voices"] = currentMap();
    for (const l of weak) voices[l] = recommendedVoices(details, [l])[0] ?? voices[l];
    set({ voices });
    setWantEach(true);
    if (weak[0]) setTarget(weak[0]);
  };

  // ---- the list ----
  const q = query.trim().toLowerCase();
  const filtered = Boolean(q || category || gender);
  const top = recommendedVoices(details, needed);
  const matches = Object.entries(details)
    .filter(([, d]) => !category || d.category === category)
    .filter(([, d]) => !gender || d.gender === gender)
    .filter(
      ([id, d]) =>
        !q ||
        [d.name, d.style, names(d.made_for), t(`agent.f.bestFor.${d.category}`), id].join(" ").toLowerCase().includes(q),
    )
    // Starred first, then the voices that suit the languages best; ads and stories go last.
    .sort(
      ([a, da], [b, db]) =>
        Number(favourites.includes(b)) - Number(favourites.includes(a)) ||
        suitability(db, needed) - suitability(da, needed) ||
        CATEGORIES.indexOf(da.category) - CATEGORIES.indexOf(db.category),
    );
  const starred = (id: string) => Number(favourites.includes(id));
  const recommended = matches
    .filter(([id]) => top.includes(id))
    .sort(([a], [b]) => starred(b) - starred(a) || top.indexOf(a) - top.indexOf(b));
  const more = matches.filter(([id]) => !top.includes(id));

  const rows = (title: string, list: typeof matches) =>
    list.length > 0 && (
      <section>
        <h4 className="mb-2 text-sm font-semibold">{title}</h4>
        <ul role="radiogroup" aria-label={title} className="grid gap-2 @3xl:grid-cols-2">
          {list.map(([id, d]) => (
            <VoiceRow
              key={id}
              id={id}
              d={d}
              selected={selectedId === id}
              favourite={favourites.includes(id)}
              needed={needed}
              disabled={disabled}
              onPick={() => pick(id)}
              onFavourite={() => toggleFavourite(id)}
            />
          ))}
        </ul>
      </section>
    );

  return (
    <div className="flex flex-col gap-5">
      {langs.length > 1 && (
        <div role="radiogroup" aria-label={t("agent.f.voiceMode")} className="grid gap-3 @2xl:grid-cols-2">
          <ModeCard
            icon={<User className="size-4" aria-hidden />}
            title={t("agent.f.oneVoice")}
            body={t("agent.f.oneVoiceBody")}
            on={!each}
            disabled={disabled}
            onClick={() => each && oneForAll(bestOfCurrent)}
          />
          <ModeCard
            icon={<Users className="size-4" aria-hidden />}
            title={t("agent.f.eachVoice")}
            body={t("agent.f.eachVoiceBody")}
            on={each}
            disabled={disabled}
            onClick={() => setWantEach(true)}
          />
        </div>
      )}

      {/* What is chosen now, language by language. In "each" mode these are the buttons to switch. */}
      <div>
        <p className="mb-2 text-[13px] font-medium">{t(each ? "agent.f.pickLanguage" : "agent.f.nowUsing")}</p>
        <ul className="grid gap-2 @md:grid-cols-2 @3xl:grid-cols-3">
          {langs.map((l, i) => {
            const d = details[current[i] ?? ""];
            const on = each && l === active;
            const body = (
              <>
                <span className="min-w-0">
                  <span className="block text-xs text-muted">{lang(l)}</span>
                  <span className="block truncate text-sm font-semibold">
                    {d ? `${d.name} · ${d.style}` : t("agent.f.noVoice")}
                  </span>
                </span>
                {d && <FitTag d={d} code={l} />}
              </>
            );
            const box = "flex w-full items-center justify-between gap-3 rounded-control border px-3 py-2 text-left";
            return (
              <li key={l}>
                {each ? (
                  <button
                    type="button"
                    aria-pressed={on}
                    onClick={() => setTarget(l)}
                    className={cn(
                      box,
                      "transition-colors",
                      on ? "border-accent bg-accent-soft/50 ring-1 ring-accent" : "border-line hover:border-muted/50",
                    )}
                  >
                    {body}
                  </button>
                ) : (
                  <div className={cn(box, "border-line bg-surface-2/40")}>{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      </div>

      {weak.length > 0 && (
        <Notice tone="warn" title={t("agent.f.weakTitle", { langs: names(weak) })}>
          <p>{t("agent.f.weakBody")}</p>
          {!disabled && (
            <div className="mt-3 flex flex-wrap gap-2">
              {betterForAll.map((id) => (
                <Button key={id} size="sm" variant="secondary" onClick={() => oneForAll(id)}>
                  {t("agent.f.useForAll", { name: `${details[id]?.name} (${details[id]?.style})` })}
                </Button>
              ))}
              <Button size="sm" variant="secondary" onClick={separateVoices}>
                {t("agent.f.useBetter", { langs: names(weak) })}
              </Button>
            </div>
          )}
        </Notice>
      )}

      <div className="flex flex-col gap-4 border-t border-line pt-5">
        <p className="font-display text-base font-semibold">
          {needed.length === 1 ? t("agent.f.chooseFor", { lang: names(needed) }) : t("agent.f.chooseForAll")}
        </p>
        <div className="grid grid-cols-1 gap-2 @md:grid-cols-2 @3xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
          <label className="flex h-10 min-w-0 items-center gap-2 rounded-control border border-line bg-surface px-3 shadow-card focus-within:border-accent @md:col-span-2 @3xl:col-span-1">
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

        {rows(t("agent.f.recommendedVoices"), recommended)}
        {rows(t("agent.f.moreVoices", { n: more.length }), more.slice(0, limit))}
        {matches.length === 0 && <p className="py-6 text-center text-sm text-muted">{t("agent.f.noVoicesMatch")}</p>}
        {(more.length > limit || filtered) && (
          <div className="flex justify-center gap-2">
            {more.length > limit && (
              <Button variant="secondary" size="sm" onClick={() => setLimit((n) => n + PAGE * 2)}>
                {t("common.loadMore")}
              </Button>
            )}
            {filtered && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setQuery("");
                  setCategory("");
                  setGender("");
                }}
              >
                {t("agent.f.clearFilters")}
              </Button>
            )}
          </div>
        )}
        <p className="text-xs text-muted">{t("agent.f.hearIt")}</p>
      </div>
    </div>
  );
}

function ModeCard({
  icon,
  title,
  body,
  on,
  disabled,
  onClick,
}: {
  icon: ReactNode;
  title: string;
  body: string;
  on: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={on}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "flex items-start gap-3 rounded-card border px-4 py-3 text-left transition-colors disabled:cursor-default",
        on ? "border-accent bg-accent-soft/50 ring-1 ring-accent" : "border-line hover:border-muted/50",
      )}
    >
      <span className={cn("mt-0.5", on ? "text-accent" : "text-muted")}>{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold">{title}</span>
        <span className="mt-0.5 block text-xs text-muted">{body}</span>
      </span>
      {on && <CircleCheck className="size-5 shrink-0 text-accent" aria-hidden />}
    </button>
  );
}

/** "Made for it" / "Speaks it well" / "May have an accent": colour, icon and words. */
function FitTag({ d, code }: { d: VoiceDetail; code: LanguageCode }) {
  const { t } = useTranslation();
  const fit = voiceFit(d, code);
  const Icon = fit === "weak" ? TriangleAlert : CircleCheck;
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1 text-[11px] font-medium",
        fit === "weak" ? "text-warn" : "text-ok",
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {t(`agent.f.fit.${fit}`)}
    </span>
  );
}

function VoiceRow({
  id,
  d,
  selected,
  favourite,
  needed,
  disabled,
  onPick,
  onFavourite,
}: {
  id: string;
  d: VoiceDetail;
  selected: boolean;
  favourite: boolean;
  needed: LanguageCode[];
  disabled?: boolean;
  onPick: () => void;
  onFavourite: () => void;
}) {
  const { t } = useTranslation();
  const lang = (code: string) => t(`languages.${code}`, { defaultValue: code });
  const weak = weakLanguages(d, needed);
  return (
    <li
      className={cn(
        "flex items-center gap-3 rounded-card border bg-surface px-3 py-2.5 transition-colors",
        selected ? "border-accent bg-accent-soft/40 ring-1 ring-accent" : "border-line hover:border-muted/50",
      )}
    >
      <PreviewButton url={voiceSampleUrl(id)} label={t("agent.f.playSample", { name: d.name })} initial={d.name[0]} />
      <button
        type="button"
        role="radio"
        aria-checked={selected}
        disabled={disabled}
        onClick={onPick}
        className="min-w-0 flex-1 text-left disabled:cursor-default"
      >
        <span className="flex flex-wrap items-baseline gap-x-2">
          <span className="font-display text-[15px] leading-tight font-semibold">{d.name}</span>
          <span className="text-xs text-muted">
            {t(`agent.f.genders.${d.gender}`)} · {d.style}
          </span>
        </span>
        <span className="mt-0.5 block text-xs text-muted">
          {t("agent.f.madeFor", { langs: d.made_for.map(lang).join(" + ") })}
        </span>
        {weak.length > 0 && (
          <span className="mt-0.5 flex items-center gap-1 text-xs text-warn">
            <TriangleAlert className="size-3 shrink-0" aria-hidden />
            {t("agent.f.accentIn", { langs: weak.map(lang).join(", ") })}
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

/** Round play button for a preview. With no recording: the `initial` when given, else a dimmed button. */
export function PreviewButton({ url, label, initial }: { url: string; label: string; initial?: string }) {
  const { t } = useTranslation();
  const { available, playing } = usePreview(url);
  if (initial && !available) {
    return (
      <span
        aria-hidden
        className="grid size-9 shrink-0 place-items-center rounded-full bg-accent-soft text-sm font-semibold text-accent"
      >
        {initial}
      </span>
    );
  }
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
