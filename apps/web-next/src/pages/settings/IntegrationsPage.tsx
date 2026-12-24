/** Integrations: a tile for each app (opening its own screen), webhooks, and what was sent.
 * The address keeps the place: ?app=slack, ?tab=webhooks, ?tab=activity. */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { listEndpoints, listIntegrations, type IntegrationState } from "../../api/integrations";
import { useAuth } from "../../auth/AuthProvider";
import { Button, ErrorState, LoadingBlock, Notice, PageHeader, StatusPill, Tabs } from "../../components/kit";
import { dateTime } from "../../lib/format";
import { AppLogo } from "./ConnectGuide";
import { ActivityTab } from "./IntegrationActivity";
import { AppScreen } from "./IntegrationApps";
import { WebhooksTab } from "./IntegrationWebhooks";

const CALLBACK_TONE: Record<string, "ok" | "bad"> = { connected: "ok", calendar: "ok", expired: "bad", denied: "bad", forbidden: "bad", google: "bad", keys: "bad", api: "bad" };
const TABS = ["apps", "webhooks", "activity"] as const;
type Tab = (typeof TABS)[number];

function Tile({ it, focus, onOpen }: { it: IntegrationState; focus: boolean; onOpen: () => void }) {
  const { t } = useTranslation();
  const connected = it.status !== "disconnected";
  const action = t(it.status === "connected" ? "integrations.manage" : connected ? "integrations.fix" : "integrations.connect");
  return (
    <li className="flex flex-col rounded-card border border-line bg-surface p-5 shadow-card">
      <div className="flex items-start justify-between gap-3">
        <AppLogo kind={it.kind} />
        {connected && <StatusPill tone={it.status === "connected" ? "ok" : "bad"}>{t(`integrations.status.${it.status}`)}</StatusPill>}
      </div>
      <h3 className="mt-4 text-base font-semibold">{it.title}</h3>
      <p className="mt-1 flex-1 text-sm text-muted">{t(`integrations.short_about.${it.kind}`, { defaultValue: it.description })}</p>
      {connected && <p className="mt-3 text-xs text-muted">{it.last_delivery_at ? t("integrations.lastSent", { at: dateTime(it.last_delivery_at) }) : t("integrations.nothingSent")}</p>}
      <Button className="mt-4" variant={it.status === "connected" ? "secondary" : "primary"} autoFocus={focus} aria-label={`${action} ${it.title}`} onClick={onOpen}>
        {action}
      </Button>
    </li>
  );
}

function Tiles({ title, apps, last, onOpen }: { title: string; apps: IntegrationState[]; last: string | null; onOpen: (kind: string) => void }) {
  if (apps.length === 0) return null;
  return (
    <section>
      <h2 className="mb-3 text-sm font-semibold">{title}</h2>
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {apps.map((it) => (
          <Tile key={it.kind} it={it} focus={it.kind === last} onOpen={() => onOpen(it.kind)} />
        ))}
      </ul>
    </section>
  );
}

function Content() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [last, setLast] = useState<string | null>(null); // the app that was open: back to its button
  const apps = useQuery({ queryKey: ["integrations"], queryFn: listIntegrations });
  const endpoints = useQuery({ queryKey: ["webhook-endpoints"], queryFn: listEndpoints });
  const failed = [apps, endpoints].find((q) => q.isError);
  if (failed) return <ErrorState error={failed.error} onRetry={() => void failed.refetch()} />;
  if (!apps.data || !endpoints.data) return <LoadingBlock rows={4} />;

  // Back from Google's sign-in page: ?connected=<app>, or ?error=<reason>.
  const done = params.get("connected");
  const resultKey = done ? (done === "google_calendar" ? "calendar" : "connected") : params.get("error");
  const tone = resultKey ? CALLBACK_TONE[resultKey] : undefined;
  const result = resultKey && tone && <Notice tone={tone} className="mb-5" lines={[t(`integrations.callback.${resultKey}`)]} />;
  const current = apps.data.find((a) => a.kind === (params.get("app") ?? done));
  if (current)
    return (
      <>
        {result}
        <AppScreen key={current.kind} it={current} onBack={() => setParams({})} onActivity={(id) => setParams({ tab: "activity", to: id })} />
      </>
    );

  const tab = TABS.find((x) => x === params.get("tab")) ?? "apps";
  const openApp = (kind: string) => {
    setLast(kind);
    setParams({ app: kind });
  };
  return (
    <>
      {result}
      <Tabs
        label={t("integrations.title")}
        tabs={TABS.map((x) => ({ value: x, label: t(`integrations.tabs.${x}`) }))}
        value={tab}
        onChange={(x: Tab) => setParams(x === "apps" ? {} : { tab: x })}
      >
        {tab === "webhooks" ? (
          <WebhooksTab endpoints={endpoints.data} />
        ) : tab === "activity" ? (
          <ActivityTab
            apps={apps.data}
            endpoints={endpoints.data}
            target={params.get("to") ?? ""}
            onTarget={(to) => setParams(to ? { tab: "activity", to } : { tab: "activity" })}
          />
        ) : (
          <div className="flex flex-col gap-8">
            <Tiles title={t("integrations.yours")} apps={apps.data.filter((a) => a.status !== "disconnected")} last={last} onOpen={openApp} />
            <Tiles title={t("integrations.available")} apps={apps.data.filter((a) => a.status === "disconnected")} last={last} onOpen={openApp} />
          </div>
        )}
      </Tabs>
    </>
  );
}

export function IntegrationsPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const isAdmin = org ? atLeast(org.role, "admin") : false;
  return (
    <>
      <PageHeader title={t("integrations.title")} subtitle={t("integrations.subtitle")} />
      {isAdmin ? <Content /> : <Notice tone="info" lines={[t("integrations.adminOnly")]} />}
    </>
  );
}
