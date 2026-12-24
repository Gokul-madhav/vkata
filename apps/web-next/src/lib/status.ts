import type { Tone } from "../components/kit";

/** One mapping from API values to the fixed status tones, used on every screen. */
const OUTCOME_TONE: Record<string, Tone> = {
  meeting_scheduled: "hot",
  interested: "ok",
  callback_requested: "neutral",
  not_interested: "warn",
  no_answer: "neutral",
  busy: "neutral",
  failed: "bad",
  no_speech: "neutral",
  other: "neutral",
};

export function outcomeTone(outcome: string): Tone {
  return OUTCOME_TONE[outcome] ?? "neutral";
}

const SENTIMENT_TONE: Record<string, Tone> = { positive: "ok", neutral: "neutral", negative: "bad", mixed: "warn" };

export function sentimentTone(sentiment: string): Tone {
  return SENTIMENT_TONE[sentiment] ?? "neutral";
}
