/** What was sent to the connected apps and webhooks: the Activity tab, and the short list on each
 * app's own screen. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { errorLines } from "../../api/client";
import { listDeliveries, replayDelivery, type Delivery, type Endpoint, type IntegrationState } from "../../api/integrations";
import { Button, Card, DataTable, ErrorState, FilterSelect, LoadingBlock, Notice, StatusPill, type Column } from "../../components/kit";
import { csvDate, dateTime } from "../../lib/format";
import { collectPages } from "../../lib/exportRows";
import { AppLogo } from "./ConnectGuide";

const TONE = { succeeded: "ok", failed: "bad", retrying: "warn", pending: "neutral", skipped: "neutral" } as const;

/** Left out on purpose (do-not-call, test call...): the api stores the reason, and counts it as done. */
const stateOf = (d: Delivery) => (d.status === "succeeded" && d.last_error?.startsWith("Not sent") ? "skipped" : d.status);

export function DeliveryPill({ state }: { state: string }) {
  const { t } = useTranslation();
  return <StatusPill tone={TONE[state as keyof typeof TONE] ?? "neutral"}>{t(`integrations.delivery.${state}`, { defaultValue: state })}</StatusPill>;
}

export function RecentActivity({ integrationId, onAll }: { integrationId: string; onAll: () => void }) {
  const { t } = useTranslation();
  const log = useQuery({
    queryKey: ["webhook-deliveries", "app", integrationId],
    queryFn: () => listDeliveries({ integration_id: integrationId, page_size: 5 }),
    refetchInterval: 10_000,
  });
  return (
    <Card
      title={t("integrations.recent")}
      action={
        <Button size="sm" variant="secondary" onClick={onAll}>
          {t("integrations.seeAll")}
        </Button>
      }
    >
      {log.isPending ? (
        <LoadingBlock rows={2} />
      ) : log.isError ? (
        <ErrorState error={log.error} onRetry={() => void log.refetch()} />
      ) : log.data.items.length === 0 ? (
        <p className="text-sm text-muted">{t("integrations.nothingYet")}</p>
      ) : (
        <ul className="-my-3 divide-y divide-line text-sm">
          {log.data.items.map((d) => (
            <li key={d.id} className="py-3">
              <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                <span className="font-medium">{t(`integrations.event.${d.event_type}`, { defaultValue: d.event_type })}</span>
                <DeliveryPill state={stateOf(d)} />
              </div>
              <p className="text-xs text-muted">{dateTime(d.created_at)}</p>
              {d.last_error && <p className="mt-1 text-xs">{d.last_error}</p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function ActivityTab({ apps, endpoints, target, onTarget }: { apps: IntegrationState[]; endpoints: Endpoint[]; target: string; onTarget: (v: string) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const isApp = apps.some((a) => a.id === target);
  const wanted = { status: status || undefined, [isApp ? "integration_id" : "endpoint_id"]: target || undefined };
  const log = useQuery({
    queryKey: ["webhook-deliveries", status, target, page],
    queryFn: () => listDeliveries({ ...wanted, page }),
    placeholderData: keepPreviousData,
    refetchInterval: 10_000,
  });
  const replay = useMutation({ mutationFn: replayDelivery, onSuccess: () => void qc.invalidateQueries({ queryKey: ["webhook-deliveries"] }) });
  const kindOf = (d: Delivery) => apps.find((a) => a.id && a.id === d.integration_id)?.kind;
  const label = (s: string) => t(`integrations.delivery.${s}`, { defaultValue: s });
  const columns: Column<Delivery>[] = [
    { key: "when", header: t("integrations.when"), optional: false, cell: (d) => <span className="whitespace-nowrap">{dateTime(d.created_at)}</span>, csv: (d) => csvDate(d.created_at) },
    {
      key: "event",
      header: t("integrations.what"),
      cell: (d) => (
        <>
          <span className="font-medium">{t(`integrations.event.${d.event_type}`, { defaultValue: d.event_type })}</span>
          {d.replay_of && <span className="block text-xs text-muted">{t("integrations.replay")}</span>}
        </>
      ),
      csv: (d) => d.event_type,
    },
    {
      key: "to",
      header: t("integrations.to"),
      hideBelow: "md",
      cell: (d) => {
        const kind = kindOf(d);
        return (
          <span className="flex items-center gap-2">
            {kind && <AppLogo kind={kind} small />}
            <span className="block max-w-56 truncate" title={d.target}>
              {d.target}
            </span>
          </span>
        );
      },
      csv: (d) => d.target,
    },
    {
      key: "status",
      header: t("calls.status"),
      cell: (d) => (
        <>
          <DeliveryPill state={stateOf(d)} />
          {d.status === "retrying" && d.next_attempt_at && (
            <span className="block text-xs text-muted">
              {t("integrations.tries", { count: d.attempts })} · {t("integrations.next", { at: dateTime(d.next_attempt_at) })}
            </span>
          )}
        </>
      ),
      csv: stateOf,
    },
    {
      key: "result",
      header: t("integrations.details"),
      hideBelow: "lg",
      cell: (d) => (
        <span className="text-xs">
          {d.last_error}
          {d.last_status_code && <span className="block text-muted">{[!d.last_error && `HTTP ${d.last_status_code}`, d.response_ms !== null && `${d.response_ms} ms`].filter(Boolean).join(" · ")}</span>}
        </span>
      ),
      csv: (d) => d.last_error ?? d.last_status_code ?? "",
    },
    {
      key: "replay",
      header: "",
      optional: false,
      align: "right",
      cell: (d) =>
        (d.status === "failed" || d.status === "succeeded") && (
          <Button size="sm" variant="secondary" onClick={() => replay.mutate(d.id)} disabled={replay.isPending}>
            {t("integrations.replayButton")}
          </Button>
        ),
    },
  ];
  const targets = [...apps.flatMap((a) => (a.id ? [{ value: a.id, label: a.title }] : [])), ...endpoints.map((e) => ({ value: e.id, label: e.description || e.url }))];
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted">{t("integrations.activityHelp")}</p>
      <Notice tone="bad" lines={replay.isError ? errorLines(replay.error) : []} />
      <DataTable
        id="deliveries"
        caption={t("integrations.tabs.activity")}
        columns={columns}
        rows={log.data?.items}
        rowKey={(d) => d.id}
        exportName="vakta-integrations"
        exportAll={() => collectPages((n) => listDeliveries({ ...wanted, page: n, page_size: 100 }))}
        loading={log.isPending}
        error={log.isError ? log.error : undefined}
        onRetry={() => void log.refetch()}
        empty={{ title: t("integrations.nothingSent"), body: t("integrations.nothingYet") }}
        toolbar={
          <>
            <FilterSelect
              label={t("integrations.to")}
              value={target}
              onChange={(v) => {
                onTarget(v);
                setPage(1);
              }}
              options={targets}
            />
            <FilterSelect
              label={t("calls.status")}
              value={status}
              onChange={(v) => {
                setStatus(v);
                setPage(1);
              }}
              options={["succeeded", "retrying", "failed", "pending"].map((s) => ({ value: s, label: label(s) }))}
            />
          </>
        }
        pagination={log.data && { page, pageSize: log.data.page_size, total: log.data.total, onPage: setPage }}
      />
    </div>
  );
}
