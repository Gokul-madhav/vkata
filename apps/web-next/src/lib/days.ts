/** Calendar days as plain "YYYY-MM-DD" strings. Worked out in UTC so the browser's own time
 * zone never shifts a day. */

function utc(day: string): Date {
  return new Date(`${day}T00:00:00Z`);
}

export function addDays(day: string, n: number): string {
  const d = utc(day);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** The first day of the month `n` months away. */
export function addMonths(day: string, n: number): string {
  const d = utc(`${day.slice(0, 7)}-01`);
  d.setUTCMonth(d.getUTCMonth() + n);
  return d.toISOString().slice(0, 10);
}

/** The whole weeks (Monday first) that cover the month of `day`. */
export function monthGrid(day: string): string[] {
  const first = `${day.slice(0, 7)}-01`;
  const start = addDays(first, -((utc(first).getUTCDay() + 6) % 7));
  const next = addMonths(day, 1);
  const days: string[] = [];
  for (let d = start; d < next || days.length % 7 !== 0; d = addDays(d, 1)) days.push(d);
  return days;
}

export function formatDay(day: string, options: Intl.DateTimeFormatOptions): string {
  return utc(day).toLocaleDateString(undefined, { ...options, timeZone: "UTC" });
}

/** "14:30" -> "2:30 pm", in the reader's own style. */
export function formatTime(hhmm: string): string {
  return new Date(`2000-01-01T${hhmm}:00Z`).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: "UTC" });
}
