import { dateTime } from "../../lib/format";
/** "hot lead, VIP;  x" -> ["hot lead", "VIP", "x"] (the server lower-cases and dedupes). */
export function splitTags(text: string): string[] {
  return text
    .split(/[,;|]/)
    .map((t) => t.trim())
    .filter(Boolean);
}

export function formatDateTime(iso: string | null | undefined): string {
  return dateTime(iso);
}

/** "Site Visit Date" -> "site_visit_date" (the server's custom field key rule). */
export function fieldKey(column: string): string {
  const key = column
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 40);
  return /^[a-z]/.test(key) ? key : `f_${key}`.slice(0, 40);
}
