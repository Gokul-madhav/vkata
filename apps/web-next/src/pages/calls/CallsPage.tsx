import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Download, PhoneCall, PhoneIncoming, PhoneMissed, PhoneOff, PhoneOutgoing, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { CALL_VIEWS, formatDuration, getCallViews, LIVE_STATUSES, listCalls, type CallListItem } from "../../api/calls";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  ButtonLink,
  Card,
  Drawer,
  EmptyState,
  ErrorState,
  LoadingBlock,
  PageHeader,
  SavedViews,
  SearchBox,
  Select,
  StatTile,
  StatusPill,
  cn,
  useCsvExport,
  type Column,
} from "../../components/kit";
import { FILTER_KEYS, useCallFilters } from "../../lib/callFilters";
import { collectPages } from "../../lib/exportRows";
import { csvDate, dateOnly, num, pct, timeOnly } from "../../lib/format";
import { callStatusTone, callWho, useValueLabel } from "../../lib/labels";
import { outcomeTone } from "../../lib/status";
import { CallDetailView } from "./CallDetail";
import { CallFilters } from "./CallFilters";
import { FailedLine } from "./CallProblem";
import { PhoneCallPanel } from "./PhoneCall";

const PAGE_SIZE = 25;

/** The calls of one day, in list order. */
function byDay(items: CallListItem[]): { day: string; date: Date; items: CallListItem[] }[] {
  const out: { day: string; date: Date; items: CallListItem[] }[] = [];
  for (const c of items) {
    const date = new Date(c.called_at);
    const day = date.toDateString();
    const last = out[out.length - 1];
    if (last?.day === day) last.items.push(c);
    else out.push({ day, date, items: [c] });
  }
  return out;
}

function useDayLabel() {
  const { t } = useTranslation();
  return (d: Date) => {
    const back = new Date();
    if (d.toDateString() === back.toDateString()) return t("calls.today");
    back.setDate(back.getDate() - 1);
    return d.toDateString() === back.toDateString() ? t("calls.yesterday") : dateOnly(d.toISOString());
  };
}

function CallIcon({ c }: { c: CallListItem }) {
  const live = c.status !== "queued" && LIVE_STATUSES.includes(c.status);
  const problem = ["failed", "blocked_compliance", "cancelled"].includes(c.status);
  const missed = ["no_answer", "busy"].includes(c.status);
  const Icon = live ? PhoneCall : problem ? PhoneOff : missed ? PhoneMissed : c.direction === "inbound" ? PhoneIncoming : PhoneOutgoing;
  return (
    <span
      className={cn(
        "grid size-10 shrink-0 place-items-center rounded-full",
        live ? "animate-pulse bg-accent text-accent-ink" : problem ? "bg-surface-2 text-bad" : missed ? "bg-surface-2 text-warn" : "bg-accent-soft text-accent",
      )}
    >
      <Icon className="size-[18px]" aria-hidden />
    </span>
  );
}

/** One call: who, what happened in a sentence, the result, how long and when. */
function CallRow({ c, href, showDate }: { c: CallListItem; href: string; showDate: boolean }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const who = callWho(c, t);
  const happened =
    c.status === "failed" ? (
      <FailedLine call={c} />
    ) : c.summary || c.reason || t(`calls.happened.${c.status === "completed" && !c.duration_s ? "short" : c.status}`, { defaultValue: label(c.status) });
  const source = c.campaign_name ?? t(c.direction === "inbound" ? "calls.incomingCall" : c.campaign_id ? "calls.campaign" : "call.testCall");
  const at = timeOnly(c.called_at);
  return (
    <li>
      <Link to={href} className="flex items-start gap-3.5 px-4 py-3.5 transition-colors hover:bg-surface-2/60 sm:px-5">
        <CallIcon c={c} />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <span className="font-semibold tabular-nums">{who}</span>
            {c.analysis_outcome && c.analysis_outcome !== "other" && c.status !== "blocked_compliance" ? (
              <StatusPill tone={outcomeTone(c.analysis_outcome)}>{label(c.analysis_outcome)}</StatusPill>
            ) : (
              <StatusPill tone={callStatusTone(c.status)}>{label(c.status)}</StatusPill>
            )}
            {c.buying_intent === "high" && <StatusPill tone="hot">{t("calls.highIntent")}</StatusPill>}
          </span>
          <span className="mt-1 line-clamp-2 block text-sm">{happened}</span>
          <span className="mt-1 block text-xs text-muted">{[c.contact_name && c.to_masked, c.agent_name, source].filter(Boolean).join(" · ")}</span>
        </span>
        <span className="shrink-0 text-right text-sm tabular-nums">
          <span className="block">{showDate ? `${dateOnly(c.called_at)}, ${at}` : at}</span>
          <span className="block text-xs text-muted">{c.duration_s ? formatDuration(c.duration_s) : "—"}</span>
        </span>
      </Link>
    </li>
  );
}

export function CallsPage() {
  const { t } = useTranslation();
  const label = useValueLabel();
  const dayLabel = useDayLabel();
  const { org } = useAuth();
  const canCall = org ? atLeast(org.role, "manager") : false;
  const [filters] = useCallFilters();
  const [params, setParams] = useSearchParams();
  const used = FILTER_KEYS.filter((k) => filters[k]).length;
  const [showFilters, setShowFilters] = useState(used > 0);
  const [calling, setCalling] = useState(false);
  const csv = useCsvExport();
  const q = params.get("q") ?? "";
  const view = CALL_VIEWS.find((v) => v === params.get("view"));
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

  // New and live calls show up by themselves: fast while something is live, slowly otherwise.
  const views = useQuery({
    queryKey: ["calls", "views", filters, q],
    queryFn: () => getCallViews({ ...filters, q }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.live ? 5000 : 20_000),
  });
  const calls = useQuery({
    queryKey: ["calls", "list", filters, q, view, sort, page],
    queryFn: () => listCalls({ ...filters, q, view, sort, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some((c) => LIVE_STATUSES.includes(c.status)) ? 3000 : 20_000),
  });
  const v = views.data;
  const items = calls.data?.items ?? [];
  const pages = Math.max(1, Math.ceil((calls.data?.total ?? 0) / PAGE_SIZE));
  const dated = sort.endsWith("queued_at");
  const hrefOf = (id: string) => `?${new URLSearchParams({ ...Object.fromEntries(params), call: id })}`;
  const rows = (list: CallListItem[]) => (
    <ul className="divide-y divide-line">
      {list.map((c) => (
        <CallRow key={c.id} c={c} href={hrefOf(c.id)} showDate={!dated} />
      ))}
    </ul>
  );

  function exportCsv() {
    const col = (header: string, csv: Column<CallListItem>["csv"]): Column<CallListItem> => ({ key: header, header, csv, cell: () => null });
    const columns = [
      col(t("calls.csv.when"), (c) => csvDate(c.called_at)),
      col(t("calls.csv.number"), (c) => c.to_masked),
      col(t("calls.csv.name"), (c) => c.contact_name),
      col(t("calls.csv.direction"), (c) => c.direction),
      col(t("calls.status"), (c) => label(c.status)),
      col(t("calls.outcome"), (c) => (c.analysis_outcome ? label(c.analysis_outcome) : "")),
      col(t("calls.csv.summary"), (c) => c.summary || c.reason),
      col(t("calls.csv.agent"), (c) => c.agent_name),
      col(t("calls.campaign"), (c) => c.campaign_name),
      col(t("calls.csv.seconds"), (c) => c.duration_s),
      col(t("calls.cost"), (c) => c.cost_inr),
    ];
    void csv.save("calls", columns, () => collectPages((n) => listCalls({ ...filters, q, view, sort, page: n, page_size: 200 })));
  }

  const makeCall = canCall && (
    <Button onClick={() => setCalling(true)} icon={<PhoneCall className="size-4" aria-hidden />}>
      {t("calls.make")}
    </Button>
  );

  return (
    <>
      <PageHeader title={t("calls.title")} subtitle={t("calls.subtitle")} actions={makeCall || undefined} />
      <div className="flex flex-col gap-5">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile label={t("calls.tiles.all")} value={v ? num(v.all) : "—"} note={v?.live ? t("calls.tiles.live", { count: v.live }) : undefined} />
          <StatTile
            label={t("calls.tiles.answered")}
            value={v ? num(v.answered) : "—"}
            note={v?.answer_rate != null ? t("calls.tiles.answeredNote", { pct: pct(v.answer_rate) }) : undefined}
          />
          <StatTile label={t("calls.tiles.interested")} value={v ? num(v.interested) : "—"} note={t("calls.tiles.interestedNote")} />
          <StatTile
            label={t("calls.tiles.talk")}
            value={v ? t("calls.tiles.minutes", { n: num(Math.round(v.talk_s / 60)) }) : "—"}
            note={v?.answered ? t("calls.tiles.talkNote", { time: formatDuration(Math.round(v.talk_s / v.answered)) }) : undefined}
          />
        </div>

        <Card bodyClassName="p-0">
          <div className="flex flex-col gap-4 border-b border-line p-4 sm:px-5">
            <div className="vk-noscroll -mx-1 flex gap-2 overflow-x-auto px-1" role="group" aria-label={t("calls.show")}>
              {([undefined, ...CALL_VIEWS] as const).map((x) => (
                <button
                  key={x ?? "all"}
                  type="button"
                  aria-pressed={view === x}
                  onClick={() => setParam("view", x ?? "")}
                  className={cn(
                    "inline-flex shrink-0 items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm whitespace-nowrap transition-colors",
                    view === x ? "border-accent bg-accent-soft font-semibold text-accent" : "border-line text-muted hover:text-ink",
                  )}
                >
                  {t(`calls.views.${x ?? "all"}`)}{" "}
                  {v && <span className="text-xs tabular-nums">{num(v[x ?? "all"])}</span>}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-end gap-3">
              <SearchBox label={t("common.search")} placeholder={t("calls.searchHint")} value={q} onSearch={(s) => setParam("q", s)} />
              <div className="flex flex-wrap items-center gap-2 lg:ml-auto">
                <Button
                  size="sm"
                  variant="secondary"
                  aria-expanded={showFilters}
                  onClick={() => setShowFilters((s) => !s)}
                  icon={<SlidersHorizontal className="size-4" aria-hidden />}
                >
                  {used ? t("calls.filtersOn", { count: used }) : t("filters.label")}
                </Button>
                <span className="w-40">
                  <Select aria-label={t("calls.sort")} className="h-8 text-[13px]" value={sort} onChange={(e) => setParam("sort", e.target.value)}>
                  <option value="-queued_at">{t("calls.sortNewest")}</option>
                  <option value="queued_at">{t("calls.sortOldest")}</option>
                  <option value="-duration">{t("calls.sortLongest")}</option>
                  <option value="duration">{t("calls.sortShortest")}</option>
                </Select>
                </span>
                <SavedViews id="calls" />
                {canCall && (
                  <Button size="sm" variant="secondary" disabled={items.length === 0 || csv.busy} onClick={exportCsv} icon={<Download className="size-4" aria-hidden />}>
                    {t(csv.busy ? "table.exporting" : "table.export")}
                  </Button>
                )}
              </div>
            </div>
            {showFilters && <CallFilters />}
          </div>

          {calls.isPending ? (
            <div className="p-5">
              <LoadingBlock rows={6} />
            </div>
          ) : calls.isError ? (
            <div className="p-5">
              <ErrorState error={calls.error} onRetry={() => void calls.refetch()} />
            </div>
          ) : items.length === 0 ? (
            <div className="p-5">
              <EmptyState title={t("calls.emptyTitle")} body={t(v?.all === 0 && !used && !q ? "calls.emptyFirst" : "calls.emptyBody")} action={makeCall || undefined} />
            </div>
          ) : dated ? (
            byDay(items).map((g) => (
              <section key={g.day} aria-label={dayLabel(g.date)}>
                <h2 className="border-b border-line bg-surface-2/50 px-4 py-2 text-xs font-semibold text-muted sm:px-5">{dayLabel(g.date)}</h2>
                {rows(g.items)}
              </section>
            ))
          ) : (
            rows(items)
          )}

          {calls.data && pages > 1 && (
            <nav className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3 text-sm" aria-label={t("table.pages")}>
              <span className="text-muted">{t("calls.pageOf", { count: calls.data.total, page, pages })}</span>
              <span className="flex gap-2">
                <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))}>
                  {t("table.previous")}
                </Button>
                <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setParam("page", String(page + 1))}>
                  {t("table.next")}
                </Button>
              </span>
            </nav>
          )}
        </Card>
      </div>

      <Drawer open={calling} onClose={() => setCalling(false)} title={t("calls.make")} width="30rem">
        {calling && (
          <div className="flex flex-col gap-4">
            <p className="text-sm text-muted">{t("phoneCall.intro")}</p>
            <PhoneCallPanel />
          </div>
        )}
      </Drawer>
      <Drawer open={Boolean(open)} onClose={() => setParam("call", "")} title={t("calls.drawerTitle")} width="44rem">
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
