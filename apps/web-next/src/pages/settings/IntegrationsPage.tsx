import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  EVENT_TYPES,
  connectSheets,
  createEndpoint,
  deleteEndpoint,
  disconnectSheets,
  listDeliveries,
  listEndpoints,
  listIntegrations,
  replayDelivery,
  rotateSecret,
  sendTestEvent,
  updateEndpoint,
  updateSheets,
  type Endpoint,
  type EventType,
  type IntegrationState,
} from "../../api/integrations";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorState,
  Field,
  FilterSelect,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  StatusPill,
  Switch,
  type Column,
} from "../../components/kit";
import { dateTime } from "../../lib/format";

const STATUS_TONE = { succeeded: "ok", failed: "bad", retrying: "warn", pending: "neutral" } as const;
const CALLBACK_TONE: Record<string, "ok" | "bad"> = { connected: "ok", expired: "bad", denied: "bad", forbidden: "bad", google: "bad" };

function EventPicker({ value, onChange }: { value: EventType[]; onChange: (v: EventType[]) => void }) {
  const { t } = useTranslation();
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1 text-[13px] font-medium">{t("integrations.events")}</legend>
      {EVENT_TYPES.map((e) => (
        <Checkbox
          key={e}
          label={`${e} — ${t(`integrations.event.${e}`, { defaultValue: e })}`}
          checked={value.includes(e)}
          onChange={(ev) => onChange(ev.target.checked ? [...value, e] : value.filter((x) => x !== e))}
        />
      ))}
    </fieldset>
  );
}

function SheetsCard({ it }: { it: IntegrationState }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["integrations"] });
  const connect = useMutation({ mutationFn: connectSheets, onSuccess: ({ authorize_url }) => window.location.assign(authorize_url) });
  const patch = useMutation({ mutationFn: updateSheets, onSuccess: refresh });
  const disconnect = useMutation({ mutationFn: disconnectSheets, onSuccess: refresh });
  const connected = it.status !== "disconnected";
  return (
    <Card
      title={it.title}
      action={
        connected ? (
          <Button variant="danger" size="sm" onClick={() => disconnect.mutate()} disabled={disconnect.isPending}>
            {t("integrations.disconnect")}
          </Button>
        ) : (
          <Button size="sm" onClick={() => connect.mutate()} disabled={!it.available || connect.isPending}>
            {t("integrations.connectSheets")}
          </Button>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill tone={it.status === "connected" ? "ok" : it.status === "error" ? "bad" : "neutral"}>{t(`integrations.status.${it.status}`)}</StatusPill>
          <span className="text-muted">{it.description}</span>
        </div>
        {!it.available && !connected && <Notice tone="info" lines={[it.unavailable_reason ?? ""]} />}
        <Notice tone="bad" lines={it.last_error ? [it.last_error] : []} />
        {connected && (
          <>
            <p>
              {t("integrations.signedInAs", { email: it.account_email ?? "?" })}
              {it.spreadsheet_url && (
                <>
                  {" · "}
                  <a href={it.spreadsheet_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
                    {t("integrations.openSheet")}
                    <ExternalLink className="size-3.5" aria-hidden />
                  </a>
                </>
              )}
              {it.last_delivery_at && <span className="text-muted"> · {t("integrations.lastRow", { at: dateTime(it.last_delivery_at) })}</span>}
            </p>
            <EventPicker value={it.events} onChange={(events) => events.length && patch.mutate({ events })} />
            <Switch label={t("integrations.fullPhone")} checked={it.include_phone} onChange={(include_phone) => patch.mutate({ include_phone })} />
          </>
        )}
        <Notice tone="bad" lines={[connect, patch, disconnect].flatMap((m) => (m.isError ? errorLines(m.error) : []))} />
        {!connected && it.available && !it.last_error && <p className="text-muted">{t("integrations.notConnected")}</p>}
      </div>
    </Card>
  );
}

function EndpointRow({ e, onSecret }: { e: Endpoint; onSecret: (s: string) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["webhook-endpoints"] });
    void qc.invalidateQueries({ queryKey: ["webhook-deliveries"] });
  };
  const toggle = useMutation({ mutationFn: () => updateEndpoint(e.id, { active: !e.active }), onSuccess: refresh });
  const test = useMutation({ mutationFn: () => sendTestEvent(e.id), onSuccess: refresh });
  const rotate = useMutation({
    mutationFn: () => rotateSecret(e.id),
    onSuccess: (r) => {
      onSecret(r.secret);
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: () => deleteEndpoint(e.id), onSuccess: refresh });
  const [confirm, setConfirm] = useState(false);
  return (
    <li className="flex flex-col gap-2 border-b border-line px-5 py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <code className="min-w-0 flex-1 truncate text-sm">{e.url}</code>
        {!e.active && <StatusPill tone="neutral">{t("integrations.off")}</StatusPill>}
        {e.last_delivery_status && (
          <StatusPill tone={STATUS_TONE[e.last_delivery_status as keyof typeof STATUS_TONE] ?? "neutral"}>
            {t("integrations.last", { status: t(`integrations.delivery.${e.last_delivery_status}`, { defaultValue: e.last_delivery_status }) })}
          </StatusPill>
        )}
      </div>
      <p className="text-xs text-muted">
        {e.description && `${e.description} · `}
        {e.events.join(", ")} · {t("integrations.secretHint", { hint: e.secret_hint })}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => test.mutate()} disabled={!e.active || test.isPending}>
          {t("integrations.sendTest")}
        </Button>
        <Button size="sm" variant="secondary" onClick={() => toggle.mutate()}>
          {e.active ? t("integrations.turnOff") : t("integrations.turnOn")}
        </Button>
        <Button size="sm" variant="secondary" onClick={() => rotate.mutate()}>
          {t("integrations.newSecret")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirm(true)}>
          {t("common.delete")}
        </Button>
      </div>
      <Notice tone="bad" lines={[toggle, test, rotate, remove].flatMap((m) => (m.isError ? errorLines(m.error) : []))} />
      <ConfirmDialog open={confirm} onClose={() => setConfirm(false)} onConfirm={() => remove.mutate()} title={t("integrations.deleteTitle")} confirmLabel={t("common.delete")} danger>
        {t("integrations.deleteBody", { url: e.url })}
      </ConfirmDialog>
    </li>
  );
}

function Webhooks() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const endpoints = useQuery({ queryKey: ["webhook-endpoints"], queryFn: listEndpoints });
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [events, setEvents] = useState<EventType[]>(["call.completed", "call.analyzed"]);
  const [secret, setSecret] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: createEndpoint,
    onSuccess: (r) => {
      setSecret(r.secret);
      setUrl("");
      setDescription("");
      void qc.invalidateQueries({ queryKey: ["webhook-endpoints"] });
    },
  });
  return (
    <Card title={t("integrations.webhooks")} bodyClassName="p-0">
      <p className="px-5 pt-4 text-sm text-muted">{t("integrations.webhooksHelp")}</p>
      {secret && (
        <div className="px-5 pt-4">
          <Notice tone="warn" title={t("integrations.copySecret")}>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <code className="rounded bg-surface px-2 py-1 break-all text-ink">{secret}</code>
              <Button size="sm" variant="secondary" icon={<Copy className="size-4" aria-hidden />} onClick={() => void navigator.clipboard?.writeText(secret)}>
                {t("integrations.copy")}
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setSecret(null)}>
                {t("integrations.stored")}
              </Button>
            </div>
          </Notice>
        </div>
      )}
      {endpoints.isPending ? (
        <div className="p-5">
          <LoadingBlock rows={2} />
        </div>
      ) : endpoints.isError ? (
        <div className="p-5">
          <ErrorState error={endpoints.error} onRetry={() => void endpoints.refetch()} />
        </div>
      ) : endpoints.data.length === 0 ? (
        <div className="p-5">
          <EmptyState title={t("integrations.noEndpoints")} />
        </div>
      ) : (
        <ul className="mt-2">
          {endpoints.data.map((e) => (
            <EndpointRow key={e.id} e={e} onSecret={setSecret} />
          ))}
        </ul>
      )}
      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          create.mutate({ url, description, events });
        }}
        className="flex flex-col gap-3 border-t border-line bg-surface-2/40 px-5 py-4"
        aria-label={t("integrations.addEndpoint")}
      >
        <h3 className="text-sm font-semibold">{t("integrations.addEndpoint")}</h3>
        <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
          <Field label={t("integrations.url")}>
            {(p) => <Input {...p} type="url" required placeholder="https://example.com/vkata-webhook" value={url} onChange={(e) => setUrl(e.target.value)} />}
          </Field>
          <Field label={t("integrations.description")}>{(p) => <Input {...p} maxLength={200} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        </div>
        <EventPicker value={events} onChange={setEvents} />
        <div>
          <Button type="submit" disabled={!url || events.length === 0 || create.isPending}>
            {t("integrations.addEndpoint")}
          </Button>
        </div>
        <Notice tone="bad" lines={create.isError ? errorLines(create.error) : []} />
      </form>
    </Card>
  );
}

type Delivery = Awaited<ReturnType<typeof listDeliveries>>["items"][number];

function DeliveryLog() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const log = useQuery({
    queryKey: ["webhook-deliveries", status, page],
    queryFn: () => listDeliveries({ status: status || undefined, page }),
    placeholderData: keepPreviousData,
    refetchInterval: 10_000,
  });
  const replay = useMutation({ mutationFn: replayDelivery, onSuccess: () => void qc.invalidateQueries({ queryKey: ["webhook-deliveries"] }) });
  const deliveryLabel = (s: string) => t(`integrations.delivery.${s}`, { defaultValue: s });
  const columns: Column<Delivery>[] = [
    { key: "when", header: t("integrations.when"), optional: false, cell: (d) => <span className="whitespace-nowrap">{dateTime(d.created_at)}</span>, csv: (d) => d.created_at },
    {
      key: "event",
      header: t("integrations.event.title"),
      cell: (d) => (
        <>
          <code className="text-xs">{d.event_type}</code>
          {d.replay_of && <span className="block text-xs text-muted">{t("integrations.replay")}</span>}
        </>
      ),
      csv: (d) => d.event_type,
    },
    { key: "to", header: t("integrations.to"), hideBelow: "md", cell: (d) => <span className="block max-w-56 truncate" title={d.target}>{d.target}</span>, csv: (d) => d.target },
    {
      key: "status",
      header: t("calls.status"),
      cell: (d) => (
        <>
          <StatusPill tone={STATUS_TONE[d.status]}>{deliveryLabel(d.status)}</StatusPill>
          <span className="block text-xs text-muted">
            {t("integrations.tries", { count: d.attempts })}
            {d.next_attempt_at && d.status === "retrying" && ` · ${t("integrations.next", { at: dateTime(d.next_attempt_at) })}`}
          </span>
        </>
      ),
      csv: (d) => d.status,
    },
    {
      key: "result",
      header: t("integrations.result"),
      hideBelow: "lg",
      cell: (d) => (
        <span className="text-xs">
          {d.last_status_code && `HTTP ${d.last_status_code}`}
          {d.response_ms !== null && ` · ${d.response_ms} ms`}
          {d.last_error && <span className="block text-bad">{d.last_error}</span>}
        </span>
      ),
      csv: (d) => d.last_status_code ?? "",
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
  return (
    <Card title={t("integrations.log")} bodyClassName="p-0">
      <DataTable
        id="deliveries"
        caption={t("integrations.log")}
        columns={columns}
        rows={log.data?.items}
        rowKey={(d) => d.id}
        exportName="webhook-deliveries"
        loading={log.isPending}
        error={log.isError ? log.error : undefined}
        onRetry={() => void log.refetch()}
        empty={{ title: t("integrations.nothingSent") }}
        toolbar={
          <FilterSelect
            label={t("calls.status")}
            value={status}
            onChange={(v) => {
              setStatus(v);
              setPage(1);
            }}
            options={["succeeded", "retrying", "failed", "pending"].map((s) => ({ value: s, label: deliveryLabel(s) }))}
          />
        }
        pagination={log.data ? { page, pageSize: log.data.page_size, total: log.data.total, onPage: setPage } : undefined}
      />
      <Notice tone="bad" className="m-4" lines={replay.isError ? errorLines(replay.error) : []} />
    </Card>
  );
}

export function IntegrationsPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const [params] = useSearchParams();
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: listIntegrations, enabled: isAdmin });
  const resultKey = params.get("connected") ? "connected" : params.get("error");
  const tone = resultKey ? CALLBACK_TONE[resultKey] : undefined;
  return (
    <>
      <PageHeader title={t("integrations.title")} subtitle={t("integrations.subtitle")} />
      {!isAdmin ? (
        <Notice tone="info" lines={[t("integrations.adminOnly")]} />
      ) : (
        <div className="flex flex-col gap-6">
          {resultKey && tone && <Notice tone={tone} lines={[t(`integrations.callback.${resultKey}`)]} />}
          {integrations.isPending ? (
            <LoadingBlock rows={2} />
          ) : integrations.isError ? (
            <ErrorState error={integrations.error} onRetry={() => void integrations.refetch()} />
          ) : (
            integrations.data.map((it) => <SheetsCard key={it.kind} it={it} />)
          )}
          <Webhooks />
          <DeliveryLog />
        </div>
      )}
    </>
  );
}
