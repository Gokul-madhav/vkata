import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { getCampaignResults, PERSON_RESULTS, type Campaign, type PersonResult } from "../../api/campaigns";
import { Button, Card, ErrorState, LoadingBlock, Notice, StatusPill, cn, type Tone } from "../../components/kit";
import { pct } from "../../lib/format";
import { callWho } from "../../lib/labels";
import { FailedLine } from "../calls/CallProblem";

const PAGE = 25;
const TONES: Partial<Record<PersonResult, Tone>> = { booked: "hot", interested: "ok", not_interested: "warn", opted_out: "warn" };
/** The outcome filter of the Calls page that shows the same calls. */
const OUTCOME: Partial<Record<PersonResult, string>> = {
  interested: "interested",
  callback: "callback_requested",
  not_interested: "not_interested",
  silent: "no_speech",
};

/** What the campaign brought: one result per person, and a way to each call. */
export function CampaignResults({ c, live }: { c: Campaign; live: boolean }) {
  const { t } = useTranslation();
  const [only, setOnly] = useState<PersonResult | undefined>();
  const [page, setPage] = useState(1);
  const q = useQuery({
    // A person whose result changed is shown at once, also after the last call.
    queryKey: ["campaign", c.id, "results", only, page, c.results?.counts],
    queryFn: () => getCampaignResults(c.id, { result: only, page, page_size: PAGE }),
    refetchInterval: live ? 10_000 : false,
    placeholderData: keepPreviousData,
  });
  if (q.isPending) return <LoadingBlock rows={4} />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const r = q.data;
  // The numbers come with the campaign, from the same moment as its progress bar below.
  const { counts, reached } = c.results ?? r;
  const everyone = Object.values(counts).reduce((a, b) => a + b, 0);
  const pages = Math.ceil(r.total / PAGE);
  const pick = (x: PersonResult | undefined) => {
    setOnly(x);
    setPage(1);
  };
  const outcome = only && OUTCOME[only];
  return (
    <Card
      title={t("campaign.results")}
      action={
        <Link to={`/calls?campaign_id=${c.id}${outcome ? `&outcome=${outcome}` : ""}`} className="text-sm font-medium text-accent hover:underline">
          {t(outcome ? "campaign.result.openThese" : "campaign.result.openCalls")}
        </Link>
      }
    >
      <div className="flex flex-col gap-4">
        {!live && everyone > 0 && reached === 0 ? (
          <Notice tone="warn" title={t("campaign.result.nobody")} lines={[t("campaign.result.nobodyHelp")]} />
        ) : (
          <p>
            <strong className="text-[26px] leading-tight font-semibold tabular-nums">{reached}</strong>{" "}
            {t("campaign.result.reachedOf", { total: everyone, pct: everyone ? pct(reached / everyone) : "0%" })}
          </p>
        )}
        <div className="flex flex-wrap gap-2" role="group" aria-label={t("campaign.results")}>
          {[undefined, ...PERSON_RESULTS.filter((x) => counts[x] > 0)].map((x) => (
            <button
              key={x ?? "all"}
              type="button"
              aria-pressed={only === x}
              onClick={() => pick(x)}
              className={cn(
                "inline-flex min-h-9 items-center gap-2 rounded-full border px-3.5 text-sm transition-colors",
                only === x ? "border-accent bg-accent-soft font-medium" : "border-line hover:bg-surface-2",
              )}
            >
              {x ? t(`campaign.result.${x}`) : t("campaign.result.all")}
              <span className="tabular-nums text-muted">{x ? counts[x] : everyone}</span>
            </button>
          ))}
        </div>
        <ul className="divide-y divide-line border-y border-line">
          {r.items.map((p) => (
            <li key={p.contact_id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-3 text-sm">
              <span className="min-w-0 flex-1 max-sm:basis-full">
                <span className="font-medium">{callWho({ to_masked: p.to_masked, contact_name: p.name }, t)}</span>
                {p.name && <span className="ml-2 text-xs text-muted tabular-nums">{p.to_masked}</span>}
                {(p.status === "failed" || p.summary) && (
                  <span className="mt-0.5 line-clamp-2 block text-muted">
                    {p.status === "failed" && p.call_id ? (
                      <FailedLine call={{ id: p.call_id, status: p.status, reason: p.reason ?? "", hangup_cause: p.hangup_cause }} />
                    ) : (
                      p.summary
                    )}
                  </span>
                )}
              </span>
              <StatusPill tone={TONES[p.result] ?? "neutral"}>{t(`campaign.result.${p.result}`)}</StatusPill>
              {p.call_id && (
                <Link to={`/calls/${p.call_id}`} className="font-medium text-accent hover:underline" aria-label={t("campaign.result.callOf", { name: callWho({ to_masked: p.to_masked, contact_name: p.name }, t) })}>
                  {t("campaign.result.call")}
                </Link>
              )}
            </li>
          ))}
        </ul>
        {pages > 1 && (
          <div className="flex items-center justify-between gap-3 text-sm">
            <Button variant="secondary" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>
              {t("common.previousPage")}
            </Button>
            <span className="text-muted tabular-nums">
              {page} / {pages}
            </span>
            <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              {t("common.nextPage")}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}
