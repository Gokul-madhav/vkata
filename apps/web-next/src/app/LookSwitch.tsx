import { Moon, Sun, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "../components/kit/cn";
import { useTheme } from "./theme";

const KEY = "vakta-look";
const LOOKS = ["violet", "persimmon", "crimson"] as const;
type Look = (typeof LOOKS)[number];
const DOT: Record<Look, string> = { violet: "#6d4aed", persimmon: "#f87941", crimson: "#710014" };
const NAME: Record<Look, string> = { violet: "look.violet", persimmon: "look.persimmon", crimson: "look.crimson" };

function stored(): Look | null {
  try {
    return LOOKS.find((l) => l === localStorage.getItem(KEY)) ?? null;
  } catch {
    return null;
  }
}

function apply(look: Look | null) {
  if (look && look !== "violet") document.documentElement.dataset.look = look;
  else delete document.documentElement.dataset.look;
  try {
    if (look) localStorage.setItem(KEY, look);
    else localStorage.removeItem(KEY);
  } catch {
    // Storage blocked: the choice still applies until the page is closed.
  }
}

/** Small strip on the right edge to compare colour palettes on the real screens. Nobody sees it unless they open a
 * page with ?look=persimmon (index.html saves that, in this browser only). Temporary: remove it
 * with styles/persimmon.css and crimson.css, or make the new colours the default, once a palette is chosen. */
export function LookSwitch() {
  const { t } = useTranslation();
  const { theme, setTheme } = useTheme();
  const [look, setLook] = useState<Look | null>(stored);
  if (!look) return null;

  const change = (next: Look | null) => {
    apply(next);
    setLook(next);
  };
  const dark =
    theme === "system"
      ? window.matchMedia("(prefers-color-scheme: dark)").matches
      : theme === "dark";
  const icon =
    "grid size-8 place-items-center rounded-full text-white/75 hover:bg-white/10 hover:text-white";

  return (
    <div
      role="group"
      aria-label={t("look.title")}
      className="fixed top-1/2 right-1 z-[70] flex -translate-y-1/2 flex-col items-center gap-1 rounded-full bg-[#1c1d20] p-1 text-white shadow-pop ring-1 ring-white/15"
    >
      {LOOKS.map((l) => (
        <button
          key={l}
          type="button"
          aria-pressed={look === l}
          onClick={() => change(l)}
          aria-label={t(NAME[l])}
          title={t(NAME[l])}
          className={cn(
            "grid size-8 place-items-center rounded-full",
            look === l ? "bg-white" : "hover:bg-white/10",
          )}
        >
          <span
            aria-hidden
            className="size-4 rounded-full ring-1 ring-white/50"
            style={{ background: DOT[l] }}
          />
        </button>
      ))}
      <button
        type="button"
        className={icon}
        aria-label={t(dark ? "look.light" : "look.dark")}
        title={t(dark ? "look.light" : "look.dark")}
        onClick={() => setTheme(dark ? "light" : "dark")}
      >
        {dark ? (
          <Sun className="size-4" aria-hidden />
        ) : (
          <Moon className="size-4" aria-hidden />
        )}
      </button>
      <button
        type="button"
        className={icon}
        aria-label={t("look.close")}
        title={t("look.close")}
        onClick={() => change(null)}
      >
        <X className="size-4" aria-hidden />
      </button>
    </div>
  );
}
