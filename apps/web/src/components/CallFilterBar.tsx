import { useQuery } from "@tanstack/react-query";

import { listAgents } from "../api/agents";
import { humanize } from "../api/calls";
import { listCampaigns } from "../api/campaigns";
import { FIELD_OPTIONS } from "../api/analysis";
import { FILTER_KEYS, useCallFilters } from "../lib/callFilters";
import { controlClass } from "./ui/Field";

const STATUSES = ["completed", "in_progress", "ringing", "queued", "no_answer", "busy", "failed", "blocked_compliance", "cancelled"];

function Select({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string | undefined;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-xs font-medium text-muted">
      {label}
      <select className={`${controlClass} text-ink`} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        <option value="">All</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

const opts = (values: string[] | null | undefined) => (values ?? []).map((v) => ({ value: v, label: humanize(v) }));

export function CallFilterBar({ showStatus = true }: { showStatus?: boolean }) {
  const [f, set, clear] = useCallFilters();
  const campaigns = useQuery({ queryKey: ["campaigns", "all"], queryFn: listCampaigns });
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const any = FILTER_KEYS.some((k) => f[k]);
  return (
    <div className="grid grid-cols-2 items-end gap-3 sm:grid-cols-3 lg:grid-cols-5" role="group" aria-label="Filters">
      <label className="flex min-w-0 flex-col gap-1 text-xs font-medium text-muted">
        From
        <input type="date" className={`${controlClass} text-ink`} value={f.date_from ?? ""} onChange={(e) => set("date_from", e.target.value)} />
      </label>
      <label className="flex min-w-0 flex-col gap-1 text-xs font-medium text-muted">
        To
        <input type="date" className={`${controlClass} text-ink`} value={f.date_to ?? ""} onChange={(e) => set("date_to", e.target.value)} />
      </label>
      <Select
        label="Campaign"
        value={f.campaign_id}
        onChange={(v) => set("campaign_id", v)}
        options={(campaigns.data?.items ?? []).map((c) => ({ value: c.id, label: c.name }))}
      />
      <Select
        label="Agent"
        value={f.agent_id}
        onChange={(v) => set("agent_id", v)}
        options={(agents.data?.items ?? []).map((a) => ({ value: a.id, label: a.name }))}
      />
      {showStatus && <Select label="Status" value={f.status} onChange={(v) => set("status", v)} options={opts(STATUSES)} />}
      <Select label="Outcome" value={f.outcome} onChange={(v) => set("outcome", v)} options={opts(FIELD_OPTIONS.outcome)} />
      <Select label="Intent" value={f.intent} onChange={(v) => set("intent", v)} options={opts(FIELD_OPTIONS.buying_intent)} />
      <Select label="Sentiment" value={f.sentiment} onChange={(v) => set("sentiment", v)} options={opts(FIELD_OPTIONS.sentiment)} />
      {any && (
        <button type="button" className="h-9 text-left text-sm font-medium text-accent hover:underline" onClick={clear}>
          Clear filters
        </button>
      )}
    </div>
  );
}
