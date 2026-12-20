/** Step-by-step help for getting an app's keys, with a drawn example of each screen. The pictures
 * are ours, not screenshots: they always look like a light web page, also in the dark theme. */
import { ArrowLeft, ArrowRight, Check, ExternalLink } from "lucide-react";
import { useTranslation } from "react-i18next";

import calendar from "../../assets/apps/google-calendar.svg";
import sheets from "../../assets/apps/google-sheets.svg";
import hubspot from "../../assets/apps/hubspot.svg";
import slack from "../../assets/apps/slack.svg";
import whatsapp from "../../assets/apps/whatsapp.svg";
import { Button, cn } from "../../components/kit";
import { REDIRECT, type Guide, type Shot, type ShotRow } from "./connectGuides";

const LOGOS: Record<string, string> = { google_sheets: sheets, google_calendar: calendar, whatsapp, slack, hubspot };

export function AppLogo({ kind, small }: { kind: string; small?: boolean }) {
  return (
    <span className={cn("grid shrink-0 place-items-center border border-line bg-white", small ? "size-6 rounded-md" : "size-11 rounded-xl")}>
      <img src={LOGOS[kind]} alt="" className={cn("object-contain", small ? "size-3.5" : "size-6")} />
    </span>
  );
}

function Mark({ text }: { text: string }) {
  return <span className="shrink-0 rounded-full bg-[#6d4aed] px-2.5 py-1 text-xs font-semibold text-white">{text}</span>;
}

function Row({ row }: { row: ShotRow }) {
  if (row.kind === "text") return <p className="font-semibold">{row.text}</p>;
  const ring = row.mark && "ring-2 ring-[#6d4aed] ring-offset-2 ring-offset-white";
  let thing;
  if (row.kind === "button") thing = <span className={cn("rounded-lg bg-[#1f2937] px-4 py-2 text-white", ring)}>{row.text}</span>;
  else if (row.kind === "field")
    thing = (
      <span className="min-w-0">
        <span className="mb-1 block text-xs text-[#4b5563]">{row.label}</span>
        <span className={cn("block rounded-lg border border-[#d1d5db] px-3 py-2 break-words", ring)}>{row.value}</span>
      </span>
    );
  else
    thing = (
      <span className={cn("flex items-center gap-2 rounded-lg px-2 py-1 break-all", ring)}>
        {row.kind === "tick" ? (
          <span className="grid size-4 shrink-0 place-items-center rounded bg-[#1f2937] text-white">
            <Check className="size-3" />
          </span>
        ) : (
          <span className="flex h-5 w-9 shrink-0 justify-end rounded-full bg-[#15803d] p-0.5">
            <span className="size-4 rounded-full bg-white" />
          </span>
        )}
        {row.text}
      </span>
    );
  return (
    <div className="flex flex-wrap items-center gap-3">
      {thing}
      {row.mark && <Mark text={row.mark} />}
    </div>
  );
}

function ExampleScreen({ shot, redirect }: { shot: Shot; redirect: string }) {
  return (
    <div aria-hidden className="overflow-hidden rounded-xl border border-[#d1d5db] bg-white text-[13px] text-[#111827]">
      <div className="border-b border-[#e5e7eb] bg-[#f3f4f6] px-3 py-2">
        <span className="block truncate rounded-md bg-white px-3 py-1 text-xs text-[#4b5563]">{shot.url}</span>
      </div>
      <div className="flex">
        {shot.menu && (
          <ul className="hidden w-40 shrink-0 space-y-1 border-r border-[#e5e7eb] p-3 sm:block">
            {shot.menu.map((m) => (
              <li key={m} className={cn("rounded-md px-2 py-1.5", m === shot.open ? "bg-[#ede9fe] font-semibold" : "text-[#4b5563]")}>
                {m}
              </li>
            ))}
          </ul>
        )}
        <div className="min-w-0 flex-1 space-y-4 p-4">
          <p className="text-base font-semibold">{shot.title}</p>
          {shot.rows.map((r, i) => (
            <Row key={i} row={r.kind === "field" && r.value === REDIRECT ? { ...r, value: redirect } : r} />
          ))}
        </div>
      </div>
    </div>
  );
}

export function ConnectGuide({ guide, step, onStep, redirect = "" }: { guide: Guide; step: number; onStep: (n: number) => void; redirect?: string }) {
  const { t } = useTranslation();
  const s = guide.steps[step];
  if (!s) return null;
  const last = guide.steps.length - 1;
  return (
    <section aria-label={t("integrations.guide.title")} className="flex flex-col gap-4">
      <p className="text-muted">{guide.need}</p>
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="flex flex-col gap-3" aria-live="polite">
          <p className="text-muted">{t("integrations.guide.step", { n: step + 1, total: last + 1 })}</p>
          <h3 className="text-base font-semibold">{s.title}</h3>
          {s.body.map((b) => (
            <p key={b} className={b === REDIRECT ? "rounded-lg bg-subtle px-3 py-2 break-all select-all" : undefined}>
              {b === REDIRECT ? redirect : b}
            </p>
          ))}
          {s.link && (
            <a href={s.link.href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
              {s.link.label}
              <ExternalLink className="size-3.5" aria-hidden />
            </a>
          )}
        </div>
        <figure>
          <ExampleScreen shot={s.shot} redirect={redirect} />
          <figcaption className="mt-2 text-xs text-muted">{t("integrations.guide.example")}</figcaption>
        </figure>
      </div>
      <div className="flex gap-2">
        <Button type="button" size="sm" variant="secondary" icon={<ArrowLeft className="size-4" aria-hidden />} disabled={step === 0} onClick={() => onStep(step - 1)}>
          {t("integrations.guide.back")}
        </Button>
        <Button type="button" size="sm" variant="secondary" disabled={step === last} onClick={() => onStep(step + 1)}>
          {t("integrations.guide.next")}
          <ArrowRight className="size-4" aria-hidden />
        </Button>
      </div>
    </section>
  );
}
