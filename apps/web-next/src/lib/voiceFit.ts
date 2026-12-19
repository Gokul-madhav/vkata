import type { LanguageCode, VoiceDetail } from "../api/agents";

/** How a voice suits a language. Sarvam lets any voice speak any language but says they are not
 * equally strong outside their own, so we advise and never block.
 * own = made for it; good = recommended for it, or English from an Indian voice; weak = may have an accent. */
export type Fit = "own" | "good" | "weak";

export function voiceFit(d: VoiceDetail, lang: LanguageCode): Fit {
  if (d.made_for.includes(lang)) return "own";
  return lang === "en-IN" || d.recommended_for.includes(lang) ? "good" : "weak";
}

export const weakLanguages = (d: VoiceDetail, langs: LanguageCode[]) => langs.filter((l) => voiceFit(d, l) === "weak");

/** Higher = better for these languages together. The first one (the call starts in it) counts more. */
export function suitability(d: VoiceDetail, langs: LanguageCode[]): number {
  const points = { own: 3, good: 2, weak: 0 };
  return langs.reduce(
    (sum, l, i) => sum + (points[voiceFit(d, l)] + (d.recommended_for.includes(l) ? 1 : 0)) * (i === 0 ? 1.5 : 1),
    0,
  );
}

/** Recommended voices for using one voice in all these languages: those with the fewest weak
 * ones. The best voice made for each language comes first, then the second best of each, and so on. */
export function recommendedVoices(details: Record<string, VoiceDetail>, langs: LanguageCode[]): string[] {
  const candidates = Object.entries(details).filter(([, d]) => langs.some((l) => d.recommended_for.includes(l)));
  const fewest = Math.min(...candidates.map(([, d]) => weakLanguages(d, langs).length));
  const seen: Record<string, number> = {};
  return candidates
    .filter(([, d]) => weakLanguages(d, langs).length === fewest)
    .sort(([, a], [, b]) => suitability(b, langs) - suitability(a, langs))
    .map(([id, d]) => ({ id, turn: (seen[d.native] = (seen[d.native] ?? 0) + 1) }))
    .sort((a, b) => a.turn - b.turn)
    .map(({ id }) => id);
}
