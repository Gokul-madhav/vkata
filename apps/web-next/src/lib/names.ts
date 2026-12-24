/** Titles people put in front of their name; "Dr" is nobody's first name. */
const TITLES = new Set(["dr", "mr", "mrs", "ms", "miss", "shri", "sri", "smt", "prof", "er", "adv", "ca"]);

/** The name to greet somebody with: "Dr. Kavya Rao" -> "Kavya". Only a title: the name as it is. */
export function firstName(fullName: string | null | undefined): string {
  const words = (fullName ?? "").trim().split(/\s+/).filter(Boolean);
  const found = words.map((w) => w.replace(/^(?:dr|mr|mrs|ms|prof|smt|shri|sri)\.(?=\S)/i, "")).find((w) => !TITLES.has(w.replace(/\./g, "").toLowerCase()));
  return found ?? words[0] ?? "";
}
