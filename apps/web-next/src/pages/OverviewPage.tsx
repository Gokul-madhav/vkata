import { useQuery } from "@tanstack/react-query";
import { Megaphone, UserPlus } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { listAgents } from "../api/agents";
import { getAnalytics } from "../api/analytics";
import { atLeast } from "../api/auth";
import { useAuth } from "../auth/AuthProvider";
import { ButtonLink, EmptyState, ErrorState, LoadingBlock } from "../components/kit";
import { markTourSeen, tourSeen, usePageTour, type TourStep } from "../app/tour";
import { LOCALE } from "../lib/format";
import { firstName } from "../lib/names";
import { AgentBuilderHero } from "./home/AgentBuilderHero";
import { Agents, Campaigns, FollowUps, Numbers, RecentCalls, Results } from "./home/panels";
import { PlanFull, useAgentRoom } from "./home/PlanFull";
import { SetupStrip } from "./home/SetupStrip";
import { Welcome } from "./home/Welcome";

function isoDay(d: Date): string {
  return d.toLocaleDateString("en-CA"); // YYYY-MM-DD in local time
}

/** Home: greeting, setup steps left, the agent builder, then the last 30 days, agents, recent
 * calls, follow-ups and campaigns. Real records only. A new org sees just the first three. */
export function OverviewPage() {
  const { t, i18n } = useTranslation();
  const from = new Date();
  from.setDate(from.getDate() - 29);
  const range = { date_from: isoDay(from), date_to: isoDay(new Date()) };
  const q = useQuery({ queryKey: ["analytics", "overview", range], queryFn: () => getAnalytics(range) });
  const { org, me } = useAuth();
  const canBuild = org ? atLeast(org.role, "manager") : false;
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const room = useAgentRoom();
  const full = room.full; // no agent to offer on this plan
  // Whoever runs Vakta is not a new customer: no "build your first agent" for them.
  const first = agents.data?.items.length === 0 && !me?.platform_admin;
  const [params, setParams] = useSearchParams();
  const focusBuilder = useCallback(() => setParams({ build: "1" }, { replace: true }), [setParams]);

  const steps = useMemo<TourStep[]>(() => {
    const s = (key: string, target?: string): TourStep => ({ target, title: t(`tour.home.${key}.title`), body: t(`tour.home.${key}.body`) });
    const list = [
      // On a full plan the box to describe an agent isn't there: don't explain it.
      ...(canBuild && !full ? [s("describe", "hero"), s("modes", "modes")] : [s("welcome")]),
      s("agents", "nav-agents"),
      s("minutes", "credits"),
      s("number", "nav-numbers"),
      s("calling", "nav-calling"),
      s("results", "nav-results"),
    ];
    if (canBuild && !full) list.push({ ...s("ready", "hero"), finish: { label: t("tour.home.ready.cta"), run: focusBuilder } });
    return list;
  }, [t, canBuild, full, focusBuilder]);
  const startTour = usePageTour("home", steps);

  // "Take the tour" from another page lands here with ?tour=1.
  const wantsTour = params.get("tour") === "1";
  useEffect(() => {
    if (!wantsTour || room.asking) return; // its steps depend on the plan
    const timer = window.setTimeout(() => {
      setParams({}, { replace: true });
      startTour();
    }, 300);
    return () => window.clearTimeout(timer);
  }, [wantsTour, room.asking, setParams, startTour]);

  const [welcome, setWelcome] = useState(() => !tourSeen("welcome"));
  const closeWelcome = useCallback(() => {
    markTourSeen("welcome");
    setWelcome(false);
  }, []);

  const person = firstName(me?.user.full_name);
  const now = new Date();
  const part = now.getHours() < 12 ? "morning" : now.getHours() < 17 ? "afternoon" : "evening";
  const hasCalls = (q.data?.totals.calls ?? 0) > 0;
  const firstAgent = agents.data?.items[0];

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      {canBuild && first && welcome && (
        <Welcome
          onGuide={() => {
            closeWelcome();
            window.setTimeout(startTour, 250);
          }}
          onSkip={() => {
            closeWelcome();
            focusBuilder();
          }}
        />
      )}

      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-muted">{now.toLocaleDateString(i18n.language === "en" ? LOCALE : i18n.language, { weekday: "long", day: "numeric", month: "long" })}</p>
          <h1 className="mt-0.5 text-[28px] leading-tight font-semibold">
            {person ? t(`home.greetName.${part}`, { name: person }) : t(`home.greet.${part}`)}
          </h1>
        </div>
        {canBuild && agents.data && !first && (
          <div className="flex flex-wrap gap-2">
            <ButtonLink to="/contacts/import" variant="secondary">
              <UserPlus className="size-4" aria-hidden />
              {t("home.addContacts")}
            </ButtonLink>
            <ButtonLink to="/campaigns/new" variant="secondary">
              <Megaphone className="size-4" aria-hidden />
              {t("home.newCampaign")}
            </ButtonLink>
          </div>
        )}
      </header>

      {canBuild && !me?.platform_admin && <SetupStrip />}
      {canBuild && !agents.isPending && !room.asking && (!full ? (
        <AgentBuilderHero first={first} />
      ) : (
        // Asked for ("New agent"): why there is none. Otherwise nothing to sell on every visit.
        params.get("build") === "1" && <PlanFull limit={room.limit} />
      ))}

      {q.isPending ? (
        <LoadingBlock rows={4} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : hasCalls ? (
        <Numbers a={q.data} />
      ) : first && canBuild ? null : (
        <EmptyState
          title={t("overview.emptyTitle")}
          body={t("overview.emptyBody")}
          action={
            canBuild && firstAgent ? (
              <ButtonLink to={`/agents/${firstAgent.id}/test`} variant="secondary">
                {t("home.tryCall")}
              </ButtonLink>
            ) : undefined
          }
        />
      )}

      {agents.data && !first && <Agents items={agents.data.items} canBuild={canBuild} />}

      {hasCalls && q.data && (
        <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div className="space-y-6">
            <RecentCalls />
            <Results a={q.data} />
          </div>
          <div className="space-y-6">
            <FollowUps counts={q.data.followups} />
            <Campaigns canBuild={canBuild} />
          </div>
        </div>
      )}
    </div>
  );
}
