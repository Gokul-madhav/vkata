/** The Webhooks tab: send events to the business's own systems. A signing secret is shown once. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { errorLines } from "../../api/client";
import { createEndpoint, deleteEndpoint, rotateSecret, sendTestEvent, updateEndpoint, type Endpoint, type EventType } from "../../api/integrations";
import { Button, Card, ConfirmDialog, EmptyState, Field, Input, Notice, Switch, useToast } from "../../components/kit";
import { dateTime } from "../../lib/format";
import { DeliveryPill } from "./IntegrationActivity";
import { EventPicker } from "./IntegrationApps";

const useRefresh = () => {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["webhook-endpoints"] });
    void qc.invalidateQueries({ queryKey: ["webhook-deliveries"] });
  };
};

function EndpointRow({ e, onSecret }: { e: Endpoint; onSecret: (s: string) => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const refresh = useRefresh();
  const [confirm, setConfirm] = useState<"delete" | "secret" | null>(null);
  const toggle = useMutation({ mutationFn: (active: boolean) => updateEndpoint(e.id, { active }), onSuccess: refresh });
  const test = useMutation({
    mutationFn: () => sendTestEvent(e.id),
    onSuccess: () => {
      toast(t("integrations.testQueued"));
      refresh();
    },
  });
  const rotate = useMutation({
    mutationFn: () => rotateSecret(e.id),
    onSuccess: (r) => {
      onSecret(r.secret);
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: () => deleteEndpoint(e.id), onSuccess: refresh });
  return (
    <Card>
      <div className="flex flex-col gap-4 text-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            {e.description && <p className="text-base font-semibold">{e.description}</p>}
            <code className="block text-sm break-all">{e.url}</code>
          </div>
          <Switch label={t(e.active ? "integrations.on" : "integrations.off")} checked={e.active} onChange={(v) => toggle.mutate(v)} />
        </div>
        <ul className="flex flex-wrap gap-2" aria-label={t("integrations.events")}>
          {e.events.map((x) => (
            <li key={x} className="rounded-full bg-surface-2 px-3 py-1 text-xs">
              {t(`integrations.event.${x}`, { defaultValue: x })}
            </li>
          ))}
        </ul>
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
          {e.last_delivery_status && <DeliveryPill state={e.last_delivery_status} />}
          {e.last_delivery_at && <span>{t("integrations.lastSent", { at: dateTime(e.last_delivery_at) })}</span>}
          <span>{t("integrations.secretHint", { hint: e.secret_hint })}</span>
        </p>
        <div className="flex flex-wrap gap-2 border-t border-line pt-4">
          <Button size="sm" variant="secondary" onClick={() => test.mutate()} disabled={!e.active || test.isPending}>
            {t("integrations.sendTest")}
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setConfirm("secret")}>
            {t("integrations.newSecret")}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirm("delete")}>
            {t("common.delete")}
          </Button>
        </div>
        <Notice tone="bad" lines={[toggle, test, rotate, remove].flatMap((m) => (m.isError ? errorLines(m.error) : []))} />
      </div>
      <ConfirmDialog
        open={confirm === "delete"}
        onClose={() => setConfirm(null)}
        onConfirm={() => {
          remove.mutate();
          setConfirm(null);
        }}
        title={t("integrations.deleteTitle")}
        confirmLabel={t("common.delete")}
        danger
      >
        {t("integrations.deleteBody", { url: e.url })}
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === "secret"}
        onClose={() => setConfirm(null)}
        onConfirm={() => {
          rotate.mutate();
          setConfirm(null);
        }}
        title={t("integrations.secretTitle")}
        confirmLabel={t("integrations.newSecret")}
      >
        {t("integrations.secretBody")}
      </ConfirmDialog>
    </Card>
  );
}

function AddForm({ onAdded, onCancel }: { onAdded: (secret: string) => void; onCancel?: () => void }) {
  const { t } = useTranslation();
  const refresh = useRefresh();
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [events, setEvents] = useState<EventType[]>(["call.completed", "call.analyzed"]);
  const create = useMutation({
    mutationFn: createEndpoint,
    onSuccess: (r) => {
      onAdded(r.secret);
      refresh();
    },
  });
  return (
    <Card title={t("integrations.addEndpoint")}>
      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          create.mutate({ url, description, events });
        }}
        className="flex flex-col gap-4"
        aria-label={t("integrations.addEndpoint")}
      >
        <div className="grid gap-4 sm:grid-cols-[2fr_1fr]">
          <Field label={t("integrations.url")}>
            {(p) => <Input {...p} type="url" required placeholder="https://example.com/vakta" value={url} onChange={(e) => setUrl(e.target.value)} />}
          </Field>
          <Field label={t("integrations.description")}>{(p) => <Input {...p} maxLength={200} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        </div>
        <EventPicker value={events} onChange={setEvents} />
        <Notice tone="bad" lines={create.isError ? errorLines(create.error) : []} />
        <div className="flex gap-2">
          <Button type="submit" disabled={!url || events.length === 0 || create.isPending}>
            {t("integrations.add")}
          </Button>
          {onCancel && (
            <Button type="button" variant="secondary" onClick={onCancel}>
              {t("common.cancel")}
            </Button>
          )}
        </div>
      </form>
    </Card>
  );
}

export function WebhooksTab({ endpoints }: { endpoints: Endpoint[] }) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <p className="max-w-2xl text-sm text-muted">{t("integrations.webhooksHelp")}</p>
        {!adding && endpoints.length > 0 && (
          <Button icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            {t("integrations.addEndpoint")}
          </Button>
        )}
      </div>
      {secret && (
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
      )}
      {adding && (
        <AddForm
          onCancel={() => setAdding(false)}
          onAdded={(s) => {
            setSecret(s);
            setAdding(false);
          }}
        />
      )}
      {endpoints.map((e) => (
        <EndpointRow key={e.id} e={e} onSecret={setSecret} />
      ))}
      {!adding && endpoints.length === 0 && (
        <EmptyState
          title={t("integrations.noEndpoints")}
          body={t("integrations.noEndpointsBody")}
          action={<Button onClick={() => setAdding(true)}>{t("integrations.addEndpoint")}</Button>}
        />
      )}
      <details className="rounded-card border border-line bg-surface text-sm shadow-card">
        <summary className="cursor-pointer px-5 py-3.5 font-semibold">{t("integrations.forDevelopers")}</summary>
        <p className="border-t border-line px-5 py-4 text-muted">{t("integrations.signing")}</p>
      </details>
    </div>
  );
}
