/** Number formatting for dashboards (Phase 8). */

export function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`;
}

export function seconds(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  const m = Math.floor(v / 60);
  const s = Math.round(v % 60);
  return m ? `${m}m ${s}s` : `${s}s`;
}

/** Dates look the same for everybody, whatever the browser's language: Indian order, AM and PM. */
export const LOCALE = "en-IN";
const upper = (s: string) => s.replace(/\b[ap]\.?m\b\.?/gi, (m) => m.replace(/\./g, "").toUpperCase());

/** "5:55 PM". */
export function timeOnly(at: string | number | Date, options: Intl.DateTimeFormatOptions = {}): string {
  return upper(new Date(at).toLocaleTimeString(LOCALE, { hour: "numeric", minute: "2-digit", ...options }));
}

/** "18:30" or "18:30:00" -> "6:30 PM". */
export function clockTime(hhmm: string): string {
  return timeOnly(`2000-01-01T${hhmm.slice(0, 5)}:00Z`, { timeZone: "UTC" });
}

/** For a spreadsheet: "24/12/2026 17:55", in Indian time. */
export function csvDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const p = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
  return p.replace(",", "");
}

/** Short, readable date and time: "3 Dec, 5:55 PM", with the year only when it is not this year. */
export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return upper(
    d.toLocaleString(LOCALE, {
      day: "numeric",
      month: "short",
      ...(sameYear ? {} : { year: "numeric" }),
      hour: "numeric",
      minute: "2-digit",
    }),
  );
}

/** Short date: "3 Dec" (or "3 Dec 2025" in another year). */
export function dateOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleDateString(LOCALE, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

/** Credits: "87.50". Amounts under a hundredth keep their third decimal, so a small charge never reads as nothing. */
export function credits(n: number | string): string {
  const v = Number(n);
  return v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: Math.abs(v) < 0.01 ? 3 : 2 });
}

/** A number the Indian way: "1,20,000". */
export function num(n: number | string, digits = 0): string {
  return Number(n).toLocaleString("en-IN", { maximumFractionDigits: digits });
}
