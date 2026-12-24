/** i18n (react-i18next). Every visible string goes through t() from day one.
 * English is the source; Telugu and Hindi were written by Claude and need a native speaker's
 * review before customers see them (docs/ui/brand.md). */
import i18n, { type BackendModule } from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./locales/en.json";

export const LANGUAGES = [
  { code: "en", label: "English", partial: false },
  // Partial: many settings pages still show English.
  { code: "te", label: "తెలుగు", partial: true },
  { code: "hi", label: "हिन्दी", partial: true },
] as const;
export type Language = (typeof LANGUAGES)[number]["code"];

const STORAGE_KEY = "vakta-lang";

function stored(): Language {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === "te" || v === "hi" ? v : "en";
  } catch {
    return "en";
  }
}

/** Hindi and Telugu are downloaded only when chosen. */
const LOCALES: Record<string, () => Promise<{ default: object }>> = {
  hi: () => import("./locales/hi.json"),
  te: () => import("./locales/te.json"),
};
const files: BackendModule = {
  type: "backend",
  init: () => undefined,
  read: (lng, _ns, done) => {
    const load = LOCALES[lng];
    if (!load) return done(null, {});
    load().then(
      (m) => done(null, m.default as Record<string, never>),
      (e: unknown) => done(e instanceof Error ? e : new Error(String(e)), false),
    );
  },
};

/** Settles once the chosen language is there (or could not be loaded: then English shows). */
export const i18nReady = i18n
  .use(files)
  .use(initReactI18next)
  .init({
    resources: { en: { translation: en } },
    partialBundledLanguages: true,
    lng: stored(),
    fallbackLng: "en",
    interpolation: { escapeValue: false }, // React already escapes
    returnNull: false,
    react: { useSuspense: false },
  });

i18n.on("languageChanged", (lng) => {
  document.documentElement.lang = lng;
  try {
    localStorage.setItem(STORAGE_KEY, lng);
  } catch {
    // storage blocked: the choice lasts for this tab
  }
});

export default i18n;
