import { ArrowRight, Check } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { NumberNote } from "../../app/SetupGuide";
import { useSetupItems } from "../../app/setupItems";
import { buttonClass, cn } from "../../components/kit";

/** Home: the six steps before the first real calls, ticked from real records, with the next one
 * ready to click. Gone once all are done. (The floating setup guide stays off this page.) */
export function SetupStrip() {
  const { t } = useTranslation();
  const items = useSetupItems(true);
  const i = items?.findIndex((x) => !x.done) ?? -1;
  const next = items?.[i];
  if (!items || !next) return null;
  const done = items.filter((x) => x.done).length;
  return (
    <section aria-labelledby="next-step-title" className="rounded-card border border-line bg-surface p-5 shadow-card">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <div className="min-w-0 flex-1">
          <p className="text-[13px] font-medium text-accent">{t("home.setup.kicker", { done, total: items.length })}</p>
          <h2 id="next-step-title" className="mt-0.5 text-lg font-semibold">
            {t("home.setup.next", { step: t(`setup.items.${next.key}.title`) })}
          </h2>
          <p className="mt-0.5 text-sm text-muted">{t(`nextStep.why.${next.key}`)}</p>
        </div>
        {/* Step 1 is the builder right below: no button needed. */}
        {i > 0 && (
          <Link to={next.to} className={buttonClass("primary", "md", "shrink-0")}>
            {t("setup.doIt")}
            <ArrowRight className="size-4" aria-hidden />
          </Link>
        )}
      </div>
      <ol className="mt-4 grid grid-cols-6 gap-1.5 sm:gap-3">
        {items.map((x, n) => (
          <li key={x.key}>
            <Link
              to={x.to}
              aria-current={n === i ? "step" : undefined}
              aria-label={`${t(`setup.items.${x.key}.title`)}${x.done ? ` (${t("home.setup.doneWord")})` : ""}`}
              className="group block"
            >
              <span className={cn("block h-1.5 rounded-full", x.done ? "bg-ok" : n === i ? "bg-accent" : "bg-line")} />
              <span
                className={cn(
                  "mt-2 hidden items-start gap-1.5 text-[13px] leading-snug group-hover:underline sm:flex",
                  n === i ? "font-semibold text-ink" : "text-muted",
                )}
              >
                {x.done && <Check className="mt-0.5 size-3.5 shrink-0 text-ok" aria-hidden />}
                {t(`home.setup.short.${x.key}`)}
              </span>
            </Link>
          </li>
        ))}
      </ol>
      {!items.find((x) => x.key === "number")?.done && <NumberNote className="mt-4" />}
    </section>
  );
}
