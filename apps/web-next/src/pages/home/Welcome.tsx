import { ArrowRight, Compass, Rocket } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import { useAuth } from "../../auth/AuthProvider";
import { Wordmark } from "../../components/kit";
import { firstName } from "../../lib/names";

/** First visit, no agents yet: a guided start or straight to work. */
export function Welcome({ onGuide, onSkip }: { onGuide: () => void; onSkip: () => void }) {
  const { t } = useTranslation();
  const { me } = useAuth();
  const id = useId();
  const first = useRef<HTMLButtonElement>(null);
  const name = firstName(me?.user.full_name);
  useEffect(() => {
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onSkip();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onSkip]);

  return createPortal(
    <div role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} className="fixed inset-0 z-[65] overflow-y-auto bg-surface">
      <div className="mx-auto flex min-h-full max-w-5xl flex-col items-center px-6 py-12">
        <Wordmark className="text-[28px]" />
        <div className="flex flex-1 flex-col items-center justify-center py-12 text-center">
          <h1 id={`${id}-t`} className="vk-rise text-3xl font-semibold tracking-tight sm:text-[42px] sm:leading-tight">
            {name ? t("welcome.titleName", { name }) : t("welcome.title")}
          </h1>
          <p className="mt-3 text-muted">{t("welcome.subtitle")}</p>
          <div className="mt-10 grid w-full max-w-4xl gap-5 text-left md:grid-cols-2">
            <button
              ref={first}
              type="button"
              onClick={onGuide}
              className="group flex flex-col rounded-[22px] bg-[#16151b] p-8 text-left text-white shadow-pop transition-transform hover:-translate-y-0.5 dark:bg-hero-2"
            >
              <span className="grid size-12 place-items-center rounded-xl bg-white/10">
                <Compass className="size-6" aria-hidden />
              </span>
              <span className="mt-6 text-xl font-semibold">{t("welcome.guideTitle")}</span>
              <span className="mt-2 leading-relaxed text-white/70">{t("welcome.guideBody")}</span>
              <span className="mt-6 inline-flex items-center gap-2 font-semibold">
                {t("welcome.guideCta")}
                <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </span>
            </button>
            <button
              type="button"
              onClick={onSkip}
              className="group flex flex-col rounded-[22px] border border-line bg-surface p-8 text-left transition-all hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-pop"
            >
              <span className="grid size-12 place-items-center rounded-xl bg-accent-soft text-accent">
                <Rocket className="size-6" aria-hidden />
              </span>
              <span className="mt-6 text-xl font-semibold">{t("welcome.skipTitle")}</span>
              <span className="mt-2 leading-relaxed text-muted">{t("welcome.skipBody")}</span>
              <span className="mt-6 inline-flex items-center gap-2 font-semibold">
                {t("welcome.skipCta")}
                <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
