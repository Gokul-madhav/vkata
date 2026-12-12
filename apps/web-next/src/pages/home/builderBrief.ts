import type { LanguageCode } from "../../api/agents";
import type { Brief, BuildMode, UiLanguage } from "../../api/agentBuilder";

const KEY = "vakta-build-brief";

export type DraftBrief = Omit<Brief, "ui_language">;

/** The brief survives a page reload while the questions are answered (this tab only). */
export function saveBrief(brief: DraftBrief) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(brief));
  } catch {
    // storage full or blocked: the flow still works until a reload
  }
}

export function loadBrief(): DraftBrief | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as Partial<DraftBrief>;
    if (typeof v.brief !== "string" || v.brief.trim().length < 3) return null;
    return {
      brief: v.brief,
      language: (["en-IN", "hi-IN", "te-IN", "ta-IN", "kn-IN", "ml-IN"].includes(String(v.language)) ? v.language : "en-IN") as LanguageCode,
      natural_spoken: v.natural_spoken !== false,
      mode: (["bulk", "instant", "inbound"].includes(String(v.mode)) ? v.mode : "bulk") as BuildMode,
    };
  } catch {
    return null;
  }
}

export function clearBrief() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // ignore
  }
}

export function uiLanguage(lng: string | undefined): UiLanguage {
  return lng === "te" || lng === "hi" ? lng : "en";
}

/** Where the mic should listen, from the UI language. */
export function speechLang(lng: string | undefined): string {
  return lng === "te" ? "te-IN" : lng === "hi" ? "hi-IN" : "en-IN";
}
