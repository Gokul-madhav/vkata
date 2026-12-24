import { addDays, formatDay, formatTime } from "./days";

const MONDAY = "2024-01-01";
const dayName = (d: number) => formatDay(addDays(MONDAY, d), { weekday: "short" });

/** [0,1,2,3,4,5] -> "Mon–Sat"; [0,2] -> "Mon, Wed" (0 = Monday, in order). */
export function dayRange(days: number[]): string {
  const first = days[0] ?? 0;
  const last = days[days.length - 1] ?? first;
  return days.length > 2 && last - first === days.length - 1 ? `${dayName(first)}–${dayName(last)}` : days.map(dayName).join(", ");
}

/** "10:00-20:00" -> "10:00 AM – 8:00 PM". */
export const timeRange = (range: string) => range.split("-").map(formatTime).join(" – ");

/** Open days only, days with the same hours together: "Mon–Sat 10:00 AM – 8:00 PM". */
export function hoursLine(hours: { open: boolean; start: string; end: string }[]): string {
  const groups = new Map<string, number[]>();
  hours.forEach((h, i) => {
    if (h.open) groups.set(`${h.start}-${h.end}`, [...(groups.get(`${h.start}-${h.end}`) ?? []), i]);
  });
  return [...groups].map(([range, days]) => `${dayRange(days)} ${timeRange(range)}`).join(", ");
}
