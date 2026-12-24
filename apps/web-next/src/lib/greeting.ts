/** Is the greeting written in the language the agent opens in? Told by the letters used. */

const LETTERS: Record<string, RegExp> = {
  "en-IN": /[A-Za-z]/,
  "hi-IN": /[\u0900-\u097f]/,
  "te-IN": /[\u0c00-\u0c7f]/,
  "ta-IN": /[\u0b80-\u0bff]/,
  "kn-IN": /[\u0c80-\u0cff]/,
  "ml-IN": /[\u0d00-\u0d7f]/,
  "bn-IN": /[\u0980-\u09ff]/,
  "mr-IN": /[\u0900-\u097f]/,
  "gu-IN": /[\u0a80-\u0aff]/,
  "pa-IN": /[\u0a00-\u0a7f]/,
  "od-IN": /[\u0b00-\u0b7f]/,
};

const count = (text: string, letters: RegExp) => text.match(new RegExp(letters.source, "gu"))?.length ?? 0;

/** True when the greeting is in other letters than `language` uses. English words inside an
 * Indian language are normal, so there one word in its own letters is enough; an English
 * greeting must be mostly English. */
export function greetingMismatch(greeting: string | null | undefined, language: string | undefined): boolean {
  const words = (greeting ?? "").replace(/\{\{\w+\}\}/g, "");
  const wanted = LETTERS[language ?? "en-IN"];
  if (!wanted || !/\p{L}/u.test(words)) return false;
  const own = count(words, wanted);
  return language === undefined || language === "en-IN" ? own * 2 < count(words, /\p{L}/u) : own === 0;
}
