import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { formatDateTime } from "../../api/calls";
import { errorLines } from "../../api/client";
import {
  EVENT_LABELS,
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
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";
import { controlClass } from "../../components/ui/Field";

/** Phase 9: outbound webhooks (signed, retried, replayable) and Google Sheets. Admin only. */

const CALLBACK_MESSAGES: Record<string, { tone: "ok" | "bad"; text: string }> = {
  connected: { tone: "ok", text: "Google Sheets is connected. A spreadsheet “vkata calls” was created in your Google Drive." },
  expired: { tone: "bad", text: "The Google sign-in took too long or was already used. Try again." },
  denied: { tone: "bad", text: "Google access was not granted." },
  forbidden: { tone: "bad", text: "Only an admin of this organization can connect Google Sheets." },
  google: { tone: "bad", text: "Google refused the connection. Check the OAuth client settings and try again." },
  keys: { tone: "bad", text: "Google did not accept the client ID or client secret. Copy both again." },
  api: { tone: "bad", text: "The Google Sheets API is not switched on in your Google Cloud project." },
};

const STATUS_TONE = { succeeded: "ok", failed: "bad", retrying: "warn", pending: "neutral" } as const;

function EventPicker({ value, onChange, name }: { value: EventType[]; onChange: (v: EventType[]) => void; name: string }) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1 text-xs text-muted">Events</legend>
      {EVENT_TYPES.map((e) => (
        <label key={e} className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            name={name}
            checked={value.includes(e)}
            onChange={(ev) => onChange(ev.target.checked ? [...value, e] : value.filter((x) => x !== e))}
          />
          <code className="text-xs">{e}</code> <span className="text-muted">{EVENT_LABELS[e]}</span>
        </label>
      ))}
    </fieldset>
  );
}

function SheetsCard({ it }: { it: IntegrationState }) {
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["integrations"] });
  const [id, setId] = useState("");
  const [secret, setSecret] = useState("");
  const connect = useMutation({
    mutationFn: () => connectSheets(id || secret ? { client_id: id, client_secret: secret } : {}),
    onSuccess: ({ authorize_url }) => window.location.assign(authorize_url),
  });
  const patch = useMutation({ mutationFn: updateSheets, onSuccess: refresh });
  const disconnect = useMutation({ mutationFn: disconnectSheets, onSuccess: refresh });
  const connected = it.status !== "disconnected";
  return (
    <Panel
      icon="plug"
      title={
        <>
          {it.title}
          <Badge tone={it.status === "connected" ? "ok" : it.status === "error" ? "bad" : "neutral"}>{it.status}</Badge>
        </>
      }
      description={it.description}
      bodyClassName="flex flex-col gap-3"
      actions={
        connected ? (
          <Button variant="danger" onClick={() => disconnect.mutate()} disabled={disconnect.isPending}>
            Disconnect
          </Button>
        ) : (
          <Button variant="primary" onClick={() => connect.mutate()} disabled={connect.isPending || !((id && secret) || (it.has_client && !id && !secret))}>
            Connect Google Sheets
          </Button>
        )
      }
    >
      {!connected && (
        <div className="flex flex-col gap-3 text-sm">
          <p className="text-muted">
            {it.has_client ? "Your Google keys are saved. Connect, or paste different ones." : "Paste the client ID and secret of your own Google OAuth client."} Redirect URI:{" "}
            <code className="text-xs break-all">{it.redirect_url}</code>
          </p>
          <label className="flex flex-col gap-1">
            Google client ID
            <input className={controlClass} autoComplete="off" value={id} onChange={(e) => setId(e.target.value.trim())} />
          </label>
          <label className="flex flex-col gap-1">
            Google client secret
            <input className={controlClass} type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value.trim())} />
          </label>
        </div>
      )}
      {it.last_error && <Alert tone="bad">{it.last_error}</Alert>}
      {connected && (
        <div className="flex flex-col gap-3 text-sm">
          <p>
            Signed in as <strong>{it.account_email ?? "unknown"}</strong>
            {it.spreadsheet_url && (
              <>
                {" · "}
                <a href={it.spreadsheet_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                  Open the spreadsheet ↗
                </a>
              </>
            )}
            {it.last_delivery_at && <span className="text-muted"> · last row {formatDateTime(it.last_delivery_at)}</span>}
          </p>
          <EventPicker name="sheets-events" value={it.events} onChange={(events) => events.length && patch.mutate({ events })} />
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={it.include_phone} onChange={(e) => patch.mutate({ include_phone: e.target.checked })} />
            Write full phone numbers (off: only the last 4 digits)
          </label>
        </div>
      )}
      <ErrorAlert
        lines={[connect, patch, disconnect].flatMap((m) => (m.isError ? errorLines(m.error) : []))}
      />
    </Panel>
  );
}

function SecretOnce({ secret, onClose }: { secret: string; onClose: () => void }) {
  return (
    <Alert tone="warn" title="Copy the signing secret now: it won't be shown again">
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <code className="break-all rounded bg-surface px-2 py-1 text-ink">{secret}</code>
        <Button onClick={() => void navigator.clipboard?.writeText(secret)}>Copy</Button>
        <Button onClick={onClose}>I've stored it</Button>
      </div>
    </Alert>
  );
}

function EndpointRow({ e, onSecret }: { e: Endpoint; onSecret: (s: string) => void }) {
  const qc = useQueryClient();
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["webhook-endpoints"] });
    void qc.invalidateQueries({ queryKey: ["webhook-deliveries"] });
  };
  const toggle = useMutation({ mutationFn: () => updateEndpoint(e.id, { active: !e.active }), onSuccess: refresh });
  const test = useMutation({ mutationFn: () => sendTestEvent(e.id), onSuccess: refresh });
  const rotate = useMutation({ mutationFn: () => rotateSecret(e.id), onSuccess: (r) => (onSecret(r.secret), refresh()) });
  const remove = useMutation({ mutationFn: () => deleteEndpoint(e.id), onSuccess: refresh });
  const [confirm, setConfirm] = useState(false);
  return (
    <li className="flex flex-col gap-2 border-b border-line px-5 py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <code className="min-w-0 flex-1 truncate text-sm">{e.url}</code>
        {!e.active && <Badge tone="neutral">Off</Badge>}
        {e.last_delivery_status && <Badge tone={STATUS_TONE[e.last_delivery_status as keyof typeof STATUS_TONE] ?? "neutral"}>last: {e.last_delivery_status}</Badge>}
      </div>
      <p className="text-xs text-muted">
        {e.description && `${e.description} · `}
        {e.events.join(", ")} · secret {e.secret_hint}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => test.mutate()} disabled={!e.active || test.isPending}>
          Send test event
        </Button>
        <Button size="sm" onClick={() => toggle.mutate()}>{e.active ? "Turn off" : "Turn on"}</Button>
        <Button size="sm" onClick={() => rotate.mutate()}>New secret</Button>
        {confirm ? (
          <Button size="sm" variant="danger" onClick={() => remove.mutate()}>
            Really delete
          </Button>
        ) : (
          <Button size="sm" onClick={() => setConfirm(true)}>Delete</Button>
        )}
      </div>
      <ErrorAlert lines={[toggle, test, rotate, remove].flatMap((m) => (m.isError ? errorLines(m.error) : []))} />
    </li>
  );
}

function Webhooks() {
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
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    create.mutate({ url, description, events });
  };
  return (
    <Panel
      flush
      icon="plug"
      title="Webhooks"
      description={
        <>
          vkata POSTs JSON to your URL when something happens. Each request is signed (header <code>X-Vkata-Signature</code>, HMAC-SHA256 of
          <code> timestamp.body</code> with your secret). Failed deliveries are retried for about 9 hours.
        </>
      }
    >
      {secret && (
        <div className="px-5 pt-4">
          <SecretOnce secret={secret} onClose={() => setSecret(null)} />
        </div>
      )}
      {endpoints.isPending ? (
        <Skeleton className="m-5 h-12" />
      ) : endpoints.isError ? (
        <div className="p-5">
          <ErrorAlert lines={errorLines(endpoints.error)} />
        </div>
      ) : endpoints.data.length === 0 ? (
        <EmptyState compact title="No endpoints yet." />
      ) : (
        <ul>
          {endpoints.data.map((e) => (
            <EndpointRow key={e.id} e={e} onSecret={setSecret} />
          ))}
        </ul>
      )}
      <form onSubmit={submit} className="flex flex-col gap-3 border-t border-line bg-surface-2/40 px-5 py-4" aria-label="Add a webhook endpoint">
        <h3 className="text-sm font-semibold">Add an endpoint</h3>
        <div className="flex flex-wrap gap-3">
          <label className="flex min-w-72 flex-1 flex-col gap-1 text-xs font-medium text-muted">
            URL
            <input
              className={`${controlClass} text-ink`}
              type="url"
              required
              placeholder="https://example.com/vkata-webhook"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <label className="flex min-w-48 flex-col gap-1 text-xs font-medium text-muted">
            Description
            <input className={`${controlClass} text-ink`} maxLength={200} value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
        </div>
        <EventPicker name="new-events" value={events} onChange={setEvents} />
        <div>
          <Button type="submit" variant="primary" disabled={!url || events.length === 0 || create.isPending}>
            Add endpoint
          </Button>
        </div>
        <ErrorAlert lines={create.isError ? errorLines(create.error) : []} />
      </form>
    </Panel>
  );
}

function DeliveryLog() {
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
  const pages = log.data ? Math.max(1, Math.ceil(log.data.total / log.data.page_size)) : 1;
  return (
    <Panel
      flush
      title="Delivery log"
      actions={
        <label className="flex items-center gap-2 text-xs font-medium text-muted">
          Status
          <select
            className={`${controlClass} text-ink`}
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All</option>
            {["succeeded", "retrying", "failed", "pending"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
      }
    >
      {log.isPending ? (
        <Skeleton className="m-5 h-24" />
      ) : log.isError ? (
        <div className="p-5">
          <ErrorAlert lines={errorLines(log.error)} />
        </div>
      ) : log.data.items.length === 0 ? (
        <EmptyState compact title="Nothing sent yet." />
      ) : (
        <div className={table.wrap}>
        <table className={table.table}>
          <thead className={table.thead}>
            <tr>
              <th className={table.th}>When</th>
              <th className={table.th}>Event</th>
              <th className={table.th}>To</th>
              <th className={table.th}>Status</th>
              <th className={table.th}>Result</th>
              <th className={table.th} />
            </tr>
          </thead>
          <tbody>
            {log.data.items.map((d) => (
              <tr key={d.id} className={`${table.tr} align-top`}>
                <td className={`${table.td} whitespace-nowrap`}>{formatDateTime(d.created_at)}</td>
                <td className={table.td}>
                  <code className="text-xs">{d.event_type}</code>
                  {d.replay_of && <span className="block text-xs text-muted">replay</span>}
                </td>
                <td className={`${table.td} max-w-56 truncate`} title={d.target}>
                  {d.target}
                </td>
                <td className={table.td}>
                  <Badge tone={STATUS_TONE[d.status]}>{d.status}</Badge>
                  <span className="block text-xs text-muted">
                    {d.attempts} {d.attempts === 1 ? "try" : "tries"}
                    {d.next_attempt_at && d.status === "retrying" && ` · next ${formatDateTime(d.next_attempt_at)}`}
                  </span>
                </td>
                <td className={`${table.td} text-xs`}>
                  {d.last_status_code && `HTTP ${d.last_status_code}`}
                  {d.response_ms !== null && ` · ${d.response_ms} ms`}
                  {d.last_error && <span className="block text-bad">{d.last_error}</span>}
                </td>
                <td className={`${table.td} text-right`}>
                  {(d.status === "failed" || d.status === "succeeded") && (
                    <Button size="sm" onClick={() => replay.mutate(d.id)} disabled={replay.isPending}>
                      Replay
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
      {replay.isError && (
        <div className="px-5 pb-4">
          <ErrorAlert lines={errorLines(replay.error)} />
        </div>
      )}
      {log.data && log.data.total > log.data.page_size && (
        <nav className="flex items-center justify-between border-t border-line px-5 py-3 text-sm" aria-label="Pages">
          <span className="text-muted">
            page {page} of {pages}
          </span>
          <div className="flex gap-2">
            <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <Button disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        </nav>
      )}
    </Panel>
  );
}

export function IntegrationsPage() {
  const { org } = useAuth();
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  const [params] = useSearchParams();
  const integrations = useQuery({ queryKey: ["integrations"], queryFn: listIntegrations, enabled: isAdmin });
  const result = params.get("connected") ? CALLBACK_MESSAGES.connected : params.get("error") ? CALLBACK_MESSAGES[params.get("error") ?? ""] : undefined;
  return (
    <section aria-labelledby="int-title" className="flex flex-col gap-6">
      <PageHeader
        id="int-title"
        title="Integrations"
        description="Send call results out of vkata: to your own systems with webhooks, or to Google Sheets."
      />
      {!isAdmin ? (
        <Alert tone="info">Only admins and owners can see and change integrations: they send your organization's data outside vkata.</Alert>
      ) : (
        <>
          {result && <Alert tone={result.tone}>{result.text}</Alert>}
          {integrations.isPending ? (
            <Skeleton className="h-28" />
          ) : integrations.isError ? (
            <ErrorAlert lines={errorLines(integrations.error)} />
          ) : (
            integrations.data
              .filter((it) => it.kind === "google_sheets") // the other apps are in web-next only
              .map((it) => <SheetsCard key={it.kind} it={it} />)
          )}
          <Webhooks />
          <DeliveryLog />
        </>
      )}
    </section>
  );
}
