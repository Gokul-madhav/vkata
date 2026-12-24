import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { listAgents } from "../../api/agents";
import { FIELD_OPTIONS } from "../../api/analysis";
import { listCampaigns } from "../../api/campaigns";
import { Button, DateRangePicker, FilterBar, FilterSelect } from "../../components/kit";
import { FILTER_KEYS, useCallFilters } from "../../lib/callFilters";
import { useValueLabel } from "../../lib/labels";

export const CALL_STATUSES = [
  "completed",
  "in_progress",
  "ringing",
  "queued",
  "no_answer",
  "busy",
  "failed",
  "blocked_compliance",
  "cancelled",
];

/** Filters shared by Calls and Analytics; they live in the URL so a view can be shared. */
export function CallFilters({ showStatus = true }: { showStatus?: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const [f, set, clear] = useCallFilters();
  const campaigns = useQuery({ queryKey: ["campaigns", "all"], queryFn: () => listCampaigns() });
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const opts = (values: string[] | null | undefined) => (values ?? []).map((v) => ({ value: v, label: label(v) }));
  return (
    <FilterBar label={t("filters.label")}>
      <DateRangePicker
        from={f.date_from}
        to={f.date_to}
        onChange={(k, v) => set(k === "from" ? "date_from" : "date_to", v)}
      />
      <FilterSelect
        label={t("filters.campaign")}
        value={f.campaign_id}
        onChange={(v) => set("campaign_id", v)}
        options={(campaigns.data?.items ?? []).map((c) => ({ value: c.id, label: c.name }))}
      />
      <FilterSelect
        label={t("filters.agent")}
        value={f.agent_id}
        onChange={(v) => set("agent_id", v)}
        options={(agents.data?.items ?? []).map((a) => ({ value: a.id, label: a.name }))}
      />
      {showStatus && (
        <FilterSelect label={t("filters.status")} value={f.status} onChange={(v) => set("status", v)} options={opts(CALL_STATUSES)} />
      )}
      <FilterSelect label={t("filters.outcome")} value={f.outcome} onChange={(v) => set("outcome", v)} options={opts(FIELD_OPTIONS.outcome)} />
      <FilterSelect label={t("filters.intent")} value={f.intent} onChange={(v) => set("intent", v)} options={opts(FIELD_OPTIONS.buying_intent)} />
      <FilterSelect
        label={t("filters.sentiment")}
        value={f.sentiment}
        onChange={(v) => set("sentiment", v)}
        options={opts(FIELD_OPTIONS.sentiment)}
      />
      {FILTER_KEYS.some((k) => f[k]) && (
        <Button variant="ghost" size="sm" className="h-9 justify-start text-accent" onClick={clear}>
          {t("filters.clear")}
        </Button>
      )}
    </FilterBar>
  );
}
