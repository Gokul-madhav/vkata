import { ArrowRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { useSetupItems } from "../../app/setupItems";
import { cn } from "../../components/kit";

/** Home: the one next thing to do before the first real calls (from real records). Step 1
 * (build an agent) is the builder right above, so this shows from step 2 on. */
export function NextStep() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const items = useSetupItems(true);
  if (!items) return null;
  const i = items.findIndex((x) => !x.done);
  const next = items[i];
  if (i <= 0 || !next) return null; // all done, or no agent yet (the builder covers that)
  const done = items.filter((x) => x.done).length;
  return (
    <section
      aria-labelledby="next-step-title"
      className="mb-6 flex flex-col gap-4 overflow-hidden rounded-card border border-accent/25 bg-gradient-to-br from-accent-soft via-surface to-surface p-5 shadow-card sm:flex-row sm:items-center sm:p-6"
    >
      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold tracking-wide text-accent uppercase">
          {t("nextStep.kicker", { n: i + 1, total: items.length })}
        </p>
        <h2 id="next-step-title" className="mt-1 font-display text-xl font-semibold">
          {t(`setup.items.${next.key}.title`)}
        </h2>
        <p className="mt-1 text-sm text-muted">{t(`nextStep.why.${next.key}`)}</p>
        <ol className="mt-3 flex gap-1.5" aria-label={t("setup.openGuide", { done, total: items.length })}>
          {items.map((x, n) => (
            <li
              key={x.key}
              title={t(`setup.items.${x.key}.title`)}
              className={cn("h-1.5 w-8 rounded-full", x.done ? "bg-accent" : n === i ? "bg-accent/40" : "bg-line")}
            />
          ))}
        </ol>
      </div>
      <button
        type="button"
        onClick={() => navigate(next.to)}
        className="inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-full bg-accent px-5 text-sm font-semibold text-white shadow-sm transition hover:brightness-110 focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:outline-none"
      >
        {t("setup.doIt")}
        <ArrowRight className="size-4" aria-hidden />
      </button>
    </section>
  );
}
