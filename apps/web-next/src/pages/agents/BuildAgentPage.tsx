import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Globe, Link2, Loader2, Sparkles } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate } from "react-router";

import { buildAgent, getBuilderQuestions, type BuildAnswers, type BuilderQuestions } from "../../api/agentBuilder";
import { ApiError, errorLines } from "../../api/client";
import { buildLeadPage, updateInstant } from "../../api/instant";
import { Button, ErrorState, Input, LoadingBlock, Notice, PlanLink, Stepper, Textarea, cn, useToast } from "../../components/kit";
import { hoursLine } from "../../lib/hours";
import { PlanFull, useAgentRoom } from "../home/PlanFull";
import { clearBrief, loadBrief, uiLanguage, type DraftBrief } from "../home/builderBrief";

const BASE_STEPS = ["business", "next", "collect", "objection", "never"] as const;
/** Instant-lead agents get one more question: build a web page for the leads, or use their own. */
const ALL_STEPS = [...BASE_STEPS, "website"] as const;
type Step = (typeof ALL_STEPS)[number];
type Site = "page" | "own_site";
const PAGE_CREDITS = 2;

const EMPTY: BuildAnswers = {
  business: "",
  next_step: "",
  collect: [],
  collect_more: "",
  objection: "",
  objection_response: "",
  never_say: [],
  never_say_more: "",
};

function OptionList({
  label,
  options,
  value,
  onChange,
  otherLabel,
}: {
  label: string;
  options: string[];
  value: string;
  onChange: (v: string) => void;
  otherLabel: string;
}) {
  const id = useId();
  const isOther = value !== "" && !options.includes(value);
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="sr-only">{label}</legend>
      {options.map((o) => (
        <label
          key={o}
          className={cn(
            "flex cursor-pointer items-center gap-3 rounded-xl border px-5 py-3.5 text-[15px] transition-all has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40",
            value === o
              ? "border-accent bg-accent-soft font-medium shadow-[0_0_0_3px_color-mix(in_oklab,var(--vk-accent)_12%,transparent)]"
              : "border-line bg-surface hover:border-accent/50 hover:bg-surface-2/50",
          )}
        >
          <input type="radio" name={id} className="sr-only" checked={value === o} onChange={() => onChange(o)} />
          <span className="flex-1">{o}</span>
          <span
            aria-hidden
            className={cn(
              "grid size-5 shrink-0 place-items-center rounded-full border",
              value === o ? "border-accent bg-accent text-accent-ink" : "border-line",
            )}
          >
            {value === o && <Check className="size-3" strokeWidth={3} />}
          </span>
        </label>
      ))}
      <Input
        aria-label={otherLabel}
        placeholder={otherLabel}
        value={isOther ? value : ""}
        onChange={(e) => onChange(e.target.value)}
        className={cn("h-12 rounded-xl border-dashed px-5", isOther && "border-accent")}
      />
    </fieldset>
  );
}

function Chips({ label, options, value, onChange }: { label: string; options: string[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap justify-center gap-2">
      {options.map((o) => {
        const on = value.includes(o);
        return (
          <button
            key={o}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? value.filter((x) => x !== o) : [...value, o])}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-4 py-2 text-sm transition-colors",
              on ? "border-accent/60 bg-accent-soft font-medium text-accent" : "border-line bg-surface text-ink hover:border-accent/50",
            )}
          >
            {on && <Check className="size-3.5 text-accent" aria-hidden />}
            {o}
          </button>
        );
      })}
    </div>
  );
}

/** While the single build request runs: what the builder is doing, in order. */
function Building({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useTranslation();
  const items = ["brief", "answers", "plan", "voice"] as const;
  // Brief and answers are done; the plan is written, then the voice is chosen. One request does
  // both, so the last step lights up after a while rather than on a signal.
  const [later, setLater] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setLater(true), 9000);
    return () => window.clearTimeout(timer);
  }, []);
  const active = error ? -1 : later ? 3 : 2;
  return (
    <div className="mx-auto flex max-w-md flex-col items-center py-16 text-center" aria-live="polite">
      <span className="grid size-20 place-items-center rounded-full bg-accent-soft text-accent ring-8 ring-accent-soft/50">
        {error ? <Sparkles className="size-7" aria-hidden /> : <Loader2 className="size-7 animate-spin" aria-hidden />}
      </span>
      <h1 className="mt-5 text-2xl font-semibold">{t("builder.building.title")}</h1>
      <p className="mt-1 text-sm text-muted">{t("builder.building.body")}</p>
      <ul className="mt-6 flex flex-col gap-3 text-left">
        {items.map((k, i) => {
          const done = active === -1 ? i < 2 : i < active;
          const now = i === active;
          return (
            <li key={k} className="flex items-center gap-3 text-[15px]">
              <span
                className={cn(
                  "grid size-6 place-items-center rounded-full border",
                  done ? "border-ok bg-ok text-surface" : now ? "border-accent text-accent" : "border-line text-muted",
                )}
                aria-hidden
              >
                {done ? <Check className="size-3.5" strokeWidth={3} /> : now ? <Loader2 className="size-3.5 animate-spin" /> : null}
              </span>
              <span className={cn(!done && !now && "text-muted")}>{t(`builder.building.${k}`)}</span>
            </li>
          );
        })}
      </ul>
      {error != null && (
        <div className="mt-6 w-full">
          <Notice tone="bad" title={t("builder.building.failed")} lines={errorLines(error)}>
            <PlanLink error={error} />
          </Notice>
          <Button className="mt-3" onClick={onRetry}>
            {t("common.retry")}
          </Button>
        </div>
      )}
    </div>
  );
}

function Flow({ draft }: { draft: DraftBrief }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const ui = uiLanguage(i18n.language);
  const body = { ...draft, ui_language: ui };
  const instant = draft.mode === "instant";
  const STEPS: readonly Step[] = instant ? ALL_STEPS : BASE_STEPS;
  const [step, setStep] = useState(0);
  // null = decide later on the agent's Instant leads tab (skipping never spends credits).
  const [site, setSite] = useState<Site | null>(null);
  const [answers, setAnswers] = useState<BuildAnswers>(EMPTY);
  const [seeded, setSeeded] = useState(false);
  const questions = useQuery({
    queryKey: ["builder-questions", body],
    queryFn: ({ signal }) => getBuilderQuestions(body, signal),
    staleTime: Infinity,
    retry: false,
  });
  const q: BuilderQuestions | undefined = questions.data;
  // Pre-tick the suggested details once the options arrive.
  if (q && !seeded) {
    setSeeded(true);
    setAnswers((a) => ({ ...a, collect: q.collect_options, objection: q.objection }));
  }
  const build = useMutation({
    mutationFn: () => buildAgent({ ...body, answers }),
    onSuccess: async ({ agent, calendar_hours: hours }) => {
      clearBrief();
      qc.setQueryData(["agent", agent.id], agent);
      await qc.invalidateQueries({ queryKey: ["agents"] });
      toast(t("builder.built", { name: agent.name }), "ok");
      if (hours) {
        void qc.invalidateQueries({ queryKey: ["calendar"] });
        toast(t("builder.hoursTaken", { hours: hoursLine(hours) }), "ok");
      }
      if (!instant) {
        navigate(`/agents/${agent.id}?created=1&tab=${draft.mode === "inbound" ? "incoming" : "flow"}`);
        return;
      }
      // The agent exists either way; a failed page build can be retried on the Instant leads tab.
      if (site) {
        try {
          const setup = site === "page" ? await buildLeadPage(agent.id) : await updateInstant(agent.id, { source_mode: "own_site" });
          qc.setQueryData(["instant", agent.id], setup);
          await qc.invalidateQueries({ queryKey: ["billing"] });
        } catch (e) {
          toast(errorLines(e)[0] ?? t("builder.website.failed"), "bad");
        }
      }
      navigate(`/agents/${agent.id}?created=1&tab=instant`);
    },
  });
  const set = (patch: Partial<BuildAnswers>) => setAnswers((a) => ({ ...a, ...patch }));
  const key: Step = STEPS[step] ?? "business";
  const last = step === STEPS.length - 1;

  if (build.isPending || build.isError) {
    if (build.isError && build.error instanceof ApiError && build.error.code.startsWith("plan_")) {
      return <ErrorState page error={build.error} />;
    }
    return <Building error={build.isError ? build.error : null} onRetry={() => build.mutate()} />;
  }

  const header = (
    <div className="mb-10 flex items-center justify-between gap-3">
      <Button
        variant="ghost"
        icon={<ArrowLeft className="size-4" aria-hidden />}
        onClick={() => (step === 0 ? navigate("/") : setStep(step - 1))}
      >
        {t("common.back")}
      </Button>
      <Button variant="ghost" onClick={() => build.mutate()}>
        {t("builder.skipAll")}
      </Button>
    </div>
  );

  if (questions.isPending) {
    return (
      <div className="mx-auto max-w-2xl">
        {header}
        <div className="flex flex-col items-center gap-3 py-16 text-center" aria-live="polite">
          <Loader2 className="size-7 animate-spin text-accent" aria-hidden />
          <p className="text-xl font-semibold">{t("builder.reading")}</p>
          <p className="max-w-md text-sm text-muted">“{draft.brief}”</p>
        </div>
      </div>
    );
  }
  // The plan is full, or no credits are left: say so with a way on, before any question.
  if (questions.error instanceof ApiError && questions.error.status === 402) return <ErrorState page error={questions.error} />;
  if (questions.isError) {
    return (
      <div className="mx-auto max-w-2xl">
        {header}
        <ErrorState error={questions.error} onRetry={() => void questions.refetch()} />
        <p className="mt-4 text-center text-sm text-muted">{t("builder.questionsFailed")}</p>
      </div>
    );
  }
  const data = questions.data;
  const titles: Record<Step, string> = {
    business: t("builder.q.business"),
    next: t("builder.q.next"),
    collect: t("builder.q.collect"),
    objection: t("builder.q.objection", { objection: data.objection || t("builder.q.objectionDefault") }),
    never: t("builder.q.never"),
    website: t("builder.website.title"),
  };

  return (
    <div className="mx-auto max-w-2xl">
      {header}
      <div className="mb-9 flex justify-center">
        <Stepper variant="dots" steps={STEPS.map((s) => t(`builder.steps.${s}`))} current={step} onStep={setStep} />
      </div>
      <h1 className="text-center text-2xl font-semibold tracking-tight sm:text-[30px]">{titles[key]}</h1>
      <p className="mt-2 mb-8 text-center text-sm text-muted">{key === "website" ? t("builder.website.hint") : t(`builder.q.${key}Hint`)}</p>

      {key === "business" && (
        <Textarea
          aria-label={titles.business}
          value={answers.business}
          maxLength={1000}
          placeholder={data.business_placeholder || t("builder.q.businessPlaceholder")}
          onChange={(e) => set({ business: e.target.value })}
        />
      )}
      {key === "next" && (
        <OptionList
          label={titles.next}
          options={data.next_step_options}
          value={answers.next_step}
          otherLabel={t("builder.other")}
          onChange={(next_step) => set({ next_step })}
        />
      )}
      {key === "collect" && (
        <div className="flex flex-col gap-4">
          <Chips label={titles.collect} options={data.collect_options} value={answers.collect} onChange={(collect) => set({ collect })} />
          <Input
            aria-label={t("builder.q.collectMore")}
            placeholder={t("builder.q.collectMore")}
            value={answers.collect_more}
            maxLength={500}
            onChange={(e) => set({ collect_more: e.target.value })}
          />
        </div>
      )}
      {key === "objection" && (
        <OptionList
          label={titles.objection}
          options={data.objection_options}
          value={answers.objection_response}
          otherLabel={t("builder.other")}
          onChange={(objection_response) => set({ objection_response })}
        />
      )}
      {key === "never" && (
        <div className="flex flex-col gap-4">
          <Chips label={titles.never} options={data.never_say_options} value={answers.never_say} onChange={(never_say) => set({ never_say })} />
          <Textarea
            aria-label={t("builder.q.neverMore")}
            placeholder={t("builder.q.neverMore")}
            value={answers.never_say_more}
            maxLength={1000}
            onChange={(e) => set({ never_say_more: e.target.value })}
          />
        </div>
      )}

      {key === "website" && (
        <fieldset className="grid gap-3 sm:grid-cols-2">
          <legend className="sr-only">{titles.website}</legend>
          {(
            [
              { value: "page", icon: <Globe className="size-5" aria-hidden />, title: t("builder.website.yes"), text: t("builder.website.yesText"), badge: t("instant.credits", { n: PAGE_CREDITS }) },
              { value: "own_site", icon: <Link2 className="size-5" aria-hidden />, title: t("builder.website.no"), text: t("builder.website.noText"), badge: "" },
            ] as const
          ).map((o) => (
            <label
              key={o.value}
              className={cn(
                "flex cursor-pointer flex-col gap-2 rounded-2xl border p-5 transition-all has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40",
                site === o.value
                  ? "border-accent bg-accent-soft shadow-[0_0_0_3px_color-mix(in_oklab,var(--vk-accent)_12%,transparent)]"
                  : "border-line bg-surface hover:border-accent/50",
              )}
            >
              <input type="radio" name="website" className="sr-only" checked={site === o.value} onChange={() => setSite(o.value)} />
              <span className="flex items-center justify-between gap-2">
                <span className={cn("grid size-10 place-items-center rounded-xl", site === o.value ? "bg-accent text-accent-ink" : "bg-surface-2 text-muted")}>{o.icon}</span>
                {o.badge && <span className="rounded-full bg-ink px-2 py-0.5 text-[11px] font-semibold text-bg">{o.badge}</span>}
              </span>
              <span className="font-semibold">{o.title}</span>
              <span className="text-[13px] text-muted">{o.text}</span>
            </label>
          ))}
        </fieldset>
      )}

      <div className="mt-10 flex items-center justify-center gap-3">
        <Button variant="ghost" onClick={() => (last ? build.mutate() : setStep(step + 1))}>
          {t("builder.skip")}
        </Button>
        <Button
          icon={last ? <Sparkles className="size-4" aria-hidden /> : <ArrowRight className="size-4" aria-hidden />}
          onClick={() => (last ? build.mutate() : setStep(step + 1))}
        >
          {last ? t("builder.build") : t("common.next")}
        </Button>
      </div>
    </div>
  );
}

/** /agents/build: five quick questions after the home prompt box, then the whole agent is written. */
export function BuildAgentPage() {
  const { t } = useTranslation();
  const draft = loadBrief();
  const room = useAgentRoom();
  if (!draft) return <Navigate to="/" replace />;
  if (room.asking) return <LoadingBlock rows={4} />;
  // Before the questions, not after them. The brief stays for when there is room.
  if (room.full) return <PlanFull limit={room.limit} />;
  return (
    <>
      <Flow draft={draft} />
      <p className="mt-12 text-center text-xs text-muted">
        {t("builder.note")} {t("builder.usesCredits")} <Link to="/agents/new" className="text-accent hover:underline">{t("builder.manual")}</Link>
      </p>
    </>
  );
}
