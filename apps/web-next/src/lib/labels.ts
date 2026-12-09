import { useCallback } from "react";
import { useTranslation } from "react-i18next";

import { humanize } from "../api/calls";
import type { Tone } from "../components/kit";

/** Label for an API value (status, outcome, intent…): the translation under `values.*`,
 * else the value made readable ("callback_requested" -> "Callback requested"). */
export function useValueLabel(): (value: string | null | undefined) => string {
  const { t } = useTranslation();
  return useCallback(
    (value) => (value ? t(`values.${value}`, { defaultValue: humanize(value) }) : "—"),
    [t],
  );
}

/** Call status -> fixed tone (same everywhere). */
export function callStatusTone(status: string): Tone {
  if (status === "completed") return "ok";
  if (["failed", "blocked_compliance"].includes(status)) return "bad";
  if (["in_progress", "ringing"].includes(status)) return "hot";
  if (["no_answer", "busy", "cancelled"].includes(status)) return "warn";
  return "neutral";
}

const INTENT_TONE: Record<string, Tone> = { high: "hot", medium: "ok", low: "neutral", unknown: "neutral" };
export function intentTone(intent: string): Tone {
  return INTENT_TONE[intent] ?? "neutral";
}
