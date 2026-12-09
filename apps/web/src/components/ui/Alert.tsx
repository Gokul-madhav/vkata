import type { ReactNode } from "react";

type Tone = "ok" | "bad" | "warn" | "info";

const TONES: Record<Tone, string> = {
  ok: "border-ok/30 bg-ok-bg text-ok",
  bad: "border-bad/30 bg-bad-bg text-bad",
  warn: "border-warn/30 bg-warn-bg text-warn",
  info: "border-line bg-surface-2 text-ink",
};

export function Alert({
  tone,
  title,
  children,
}: {
  tone: Tone;
  title?: string;
  children?: ReactNode;
}) {
  return (
    <div
      role={tone === "bad" ? "alert" : "status"}
      className={`rounded-lg border px-3.5 py-3 text-sm ${TONES[tone]}`}
    >
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className={title ? "mt-1" : ""}>{children}</div>}
    </div>
  );
}

/** Renders the lines from errorLines(): one line as text, several as a list. */
export function ErrorAlert({
  lines,
  title,
}: {
  lines: string[];
  title?: string;
}) {
  if (lines.length === 0) return null;
  return (
    <Alert tone="bad" title={title}>
      {lines.length === 1 ? (
        lines[0]
      ) : (
        <ul className="list-disc pl-4">
          {lines.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      )}
    </Alert>
  );
}
