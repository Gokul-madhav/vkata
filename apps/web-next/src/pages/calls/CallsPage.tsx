import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { formatDuration, formatInr, LIVE_STATUSES, listCalls, type CallListItem } from "../../api/calls";
import { useAuth } from "../../auth/AuthProvider";
import {
  ButtonLink,
  Card,
  DataTable,
  Drawer,
  PageHeader,
  SavedViews,
  SearchBox,
  Select,
  StatusPill,
  type Column,
} from "../../components/kit";
import { useCallFilters } from "../../lib/callFilters";
import { dateTime } from "../../lib/format";
import { callStatusTone, intentTone, useValueLabel } from "../../lib/labels";
import { outcomeTone } from "../../lib/status";
import { CallDetailView } from "./CallDetail";
import { CallFilters } from "./CallFilters";
import { TestCallCard } from "./TestCallCard";

const PAGE_SIZE = 25;

export function CallsPage() {
  const { t } = useTranslation();
  const label = useValueLabel();
  const { org } = useAuth();
  const canCall = org ? atLeast(org.role, "manager") : false;
  const [filters] = useCallFilters();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const sort = params.get("sort") ?? "-queued_at";
  const page = Math.max(1, Number(params.get("page") ?? "1") || 1);
  const open = params.get("call");
  const setParam = (key: string, value: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        if (key !== "page" && key !== "call") next.delete("page");
        return next;
      },
      { replace: key !== "call" },
    );

  const calls = useQuery({
    queryKey: ["calls", filters, q, sort, page],
    queryFn: () => listCalls({ ...filters, q, sort, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some((c) => LIVE_STATUSES.includes(c.status)) ? 3000 : false),
  });

  const columns: Column<CallListItem>[] = [
    {
      key: "to",
      header: t("calls.to"),
      optional: false,
      cell: (c) => (
        <>
          <Link to={`?${new URLSearchParams({ ...Object.fromEntries(params), call: c.id })}`} className="font-medium tabular-nums hover:underline">
            {c.to_masked}
          </Link>
          {c.direction === "inbound" && (
            <span className="ml-1.5 rounded-full bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent">{t("calls.incoming")}</span>
          )}
          {c.contact_name && <span className="block text-xs text-muted">{c.contact_name}</span>}
        </>
      ),
      csv: (c) => c.to_masked,
    },
    {
      key: "status",
      header: t("calls.status"),
      cell: (c) => <StatusPill tone={callStatusTone(c.status)}>{label(c.status)}</StatusPill>,
      csv: (c) => c.status,
    },
    {
      key: "outcome",
      header: t("calls.outcome"),
      hideBelow: "lg",
      cell: (c) => (c.analysis_outcome ? <StatusPill tone={outcomeTone(c.analysis_outcome)}>{label(c.analysis_outcome)}</StatusPill> : <span className="text-muted">—</span>),
      csv: (c) => c.analysis_outcome,
    },
    {
      key: "intent",
      header: t("calls.intent"),
      hideBelow: "lg",
      cell: (c) => (
        <>
          {c.buying_intent ? <StatusPill tone={intentTone(c.buying_intent)}>{label(c.buying_intent)}</StatusPill> : <span className="text-muted">—</span>}
          {c.sentiment && <span className="block text-xs text-muted">{label(c.sentiment)}</span>}
        </>
      ),
      csv: (c) => c.buying_intent,
    },
    {
      key: "campaign",
      header: t("calls.campaignAgent"),
      hideBelow: "md",
      cell: (c) => (
        <>
          {c.campaign_id ? (
            <Link to={`/campaigns/${c.campaign_id}`} className="line-clamp-1 hover:underline">
              {c.campaign_name ?? t("calls.campaign")}
            </Link>
          ) : (
            <span className="text-muted">{t("call.testCall")}</span>
          )}
          {c.agent_name && <span className="block text-xs text-muted">{c.agent_name}</span>}
        </>
      ),
      csv: (c) => c.campaign_name ?? "",
    },
    {
      key: "duration",
      header: t("calls.duration"),
      align: "right",
      sortKey: "duration",
      cell: (c) => formatDuration(c.duration_s),
      csv: (c) => c.duration_s,
    },
    { key: "cost", header: t("calls.cost"), align: "right", cell: (c) => formatInr(c.cost_inr), csv: (c) => c.cost_inr },
    {
      key: "queued",
      header: t("calls.queued"),
      hideBelow: "sm",
      sortKey: "queued_at",
      cell: (c) => <span className="whitespace-nowrap text-muted">{dateTime(c.queued_at)}</span>,
      csv: (c) => c.queued_at,
    },
  ];

  return (
    <>
      <PageHeader title={t("calls.title")} subtitle={t("calls.subtitle")} />
      <div className="flex flex-col gap-6">
        {canCall && <TestCallCard />}
        <Card title={t("calls.history")} bodyClassName="p-0" action={<SavedViews id="calls" />}>
          <div className="flex flex-col gap-4 border-b border-line p-4">
            <div className="flex flex-wrap items-end gap-3">
              <SearchBox label={t("common.search")} placeholder={t("calls.searchHint")} value={q} onSearch={(v) => setParam("q", v)} />
              <label className="ml-auto flex flex-col gap-1 text-xs font-medium text-muted">
                {t("calls.sort")}
                <Select className="h-9" value={sort} onChange={(e) => setParam("sort", e.target.value)}>
                  <option value="-queued_at">{t("calls.sortNewest")}</option>
                  <option value="queued_at">{t("calls.sortOldest")}</option>
                  <option value="-duration">{t("calls.sortLongest")}</option>
                  <option value="duration">{t("calls.sortShortest")}</option>
                </Select>
              </label>
            </div>
            <CallFilters />
          </div>
          <DataTable
            id="calls"
            caption={t("calls.history")}
            columns={columns}
            rows={calls.data?.items}
            rowKey={(c) => c.id}
            onRowClick={(c) => setParam("call", c.id)}
            sort={{ value: sort, onChange: (v) => setParam("sort", v) }}
            exportName="calls"
            loading={calls.isPending}
            error={calls.isError ? calls.error : undefined}
            onRetry={() => void calls.refetch()}
            empty={{ title: t("calls.emptyTitle"), body: t("calls.emptyBody") }}
            pagination={
              calls.data
                ? { page, pageSize: PAGE_SIZE, total: calls.data.total, onPage: (p) => setParam("page", String(p)) }
                : undefined
            }
          />
        </Card>
      </div>
      <Drawer
        open={Boolean(open)}
        onClose={() => setParam("call", "")}
        title={t("calls.drawerTitle")}
        width="44rem"
      >
        {open && (
          <div className="flex flex-col gap-4">
            <ButtonLink to={`/calls/${open}`} variant="secondary" size="sm" className="self-start" icon={<ArrowUpRight className="size-4" aria-hidden />}>
              {t("calls.openFull")}
            </ButtonLink>
            <CallDetailView callId={open} compact />
          </div>
        )}
      </Drawer>
    </>
  );
}
