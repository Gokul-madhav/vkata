/** A value from the agent config, as short readable text for the before/after view. */
export function show(value: unknown): string {
  if (value == null || value === "") return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    if (value.length === 0) return "—";
    return value
      .map((v, i) => {
        if (typeof v === "string") return `• ${v}`;
        const o = v as Record<string, unknown>;
        const head = o.label ?? o.objection ?? `#${i + 1}`;
        const tail = o.instructions ?? o.response ?? o.hint ?? "";
        return `• ${String(head)}${tail ? `: ${String(tail)}` : ""}`;
      })
      .join("\n");
  }
  return JSON.stringify(value, null, 1);
}

/** A list as its lines; anything else as its text lines. */
const lines = (value: unknown) => (value == null || value === "" ? [] : show(value).split("\n").filter((l) => l.trim() && l !== "—"));

/** Only the lines that were removed and added (a changed line is both). The same line twice counts twice. */
export function changedLines(before: unknown, after: unknown): { removed: string[]; added: string[] } {
  const less = (a: string[], b: string[]) => {
    const rest = [...b];
    return a.filter((l) => {
      const i = rest.indexOf(l);
      if (i >= 0) rest.splice(i, 1);
      return i < 0;
    });
  };
  const [a, b] = [lines(before), lines(after)];
  return { removed: less(a, b), added: less(b, a) };
}
