/** One app's screen on the Integrations page: Google Sheets, Google Calendar, WhatsApp, Slack and
 * HubSpot. Google opens its own sign-in page; the others take a key pasted from their site. A key
 * goes to the api once and never comes back. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { errorLines } from "../../api/client";
import {
  EVENT_TYPES,
  MESSAGE_NAMES,
  SHEET_EVENTS,
  connectGoogle,
  connectWithKey,
  disconnectApp,
  listTemplates,
  saveMessages,
  testMessage,
  updateApp,
  type EventType,
  type IntegrationState,
  type MessageName,
  type WhatsAppMessage,
  type WhatsAppState,
  type WhatsAppTemplate,
} from "../../api/integrations";
import { Button, Card, Checkbox, ConfirmDialog, Field, Input, LoadingBlock, Notice, Select, StatusPill, Switch, cn, useToast } from "../../components/kit";
import { dateTime } from "../../lib/format";
import { AppLogo, ConnectGuide } from "./ConnectGuide";
import { GUIDES, KEY_FIELDS } from "./connectGuides";
import { RecentActivity } from "./IntegrationActivity";

export function EventPicker({ value, onChange, options = EVENT_TYPES }: { value: EventType[]; onChange: (v: EventType[]) => void; options?: readonly EventType[] }) {
  const { t } = useTranslation();
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1 text-[13px] font-medium">{t("integrations.events")}</legend>
      {options.map((e) => (
        <Checkbox
          key={e}
          label={t(`integrations.event.${e}`, { defaultValue: e })}
          checked={value.includes(e)}
          onChange={(ev) => onChange(ev.target.checked ? [...value, e] : value.filter((x) => x !== e))}
        />
      ))}
    </fieldset>
  );
}

const useRefresh = () => {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["integrations"] });
};

/* ---------- connecting with a pasted key ---------- */

function KeyForm({ it, onDone }: { it: IntegrationState; onDone: () => void }) {
  const { kind } = it;
  const google = kind.startsWith("google_");
  const { t } = useTranslation();
  const fields = KEY_FIELDS[kind] ?? [];
  const guide = GUIDES[kind];
  const [step, setStep] = useState(0);
  const [values, setValues] = useState<Record<string, string>>({});
  const top = useRef<HTMLDivElement>(null);
  const connect = useMutation({
    /** `saved`: Google with the keys this business gave before. */
    mutationFn: async (saved: boolean) => {
      if (!google) return void (await connectWithKey(kind, values));
      window.location.assign((await connectGoogle(kind, saved ? {} : values)).authorize_url);
    },
    onSuccess: () => !google && onDone(),
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    connect.mutate(false);
  }
  return (
    <div ref={top} className="flex scroll-mt-4 flex-col gap-5">
      {google && it.has_client && (
        <div className="flex flex-col items-start gap-3 border-b border-line pb-5">
          <p>{t("integrations.guide.savedKeys")}</p>
          <Button type="button" disabled={connect.isPending} onClick={() => connect.mutate(true)}>
            {t("integrations.guide.useSaved")}
          </Button>
          <p className="text-muted">{t("integrations.guide.otherKeys")}</p>
        </div>
      )}
      {guide && <ConnectGuide guide={guide} step={step} onStep={setStep} redirect={it.redirect_url ?? ""} />}
      <form onSubmit={submit} className="flex flex-col gap-4 border-t border-line pt-5" autoComplete="off">
        <h3 className="text-base font-semibold">{t("integrations.guide.paste")}</h3>
        {fields.map((f) => (
          <div key={f.name} className="flex flex-col items-start gap-1 [&>:first-child]:w-full">
            <Field label={f.label} hint={f.example}>
              {(p) => (
                <Input
                  {...p}
                  type={f.secret ? "password" : "text"}
                  autoComplete="off"
                  value={values[f.name] ?? ""}
                  onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value.trim() }))}
                />
              )}
            </Field>
            <button
              type="button"
              className="text-[13px] font-medium text-accent hover:underline"
              onClick={() => {
                setStep(f.step);
                top.current?.scrollIntoView({ block: "start" });
              }}
            >
              {t("integrations.guide.where", { name: f.label })}
            </button>
          </div>
        ))}
        <Notice tone="bad" lines={connect.isError ? errorLines(connect.error) : []} />
        <div>
          <Button type="submit" disabled={connect.isPending || fields.some((f) => !values[f.name])}>
            {connect.isPending ? t("integrations.checking") : t(google ? "integrations.guide.toGoogle" : "integrations.connect")}
          </Button>
        </div>
      </form>
    </div>
  );
}

/* ---------- WhatsApp messages ---------- */

const OFF: WhatsAppMessage = { enabled: false, template: "", language: "", params: [] };
const TEXT = "text:";
const keyOf = (x: { name: string; language: string }) => `${x.name}|${x.language}`;

function MessageRow({
  name,
  value,
  fields,
  templates,
  onChange,
}: {
  name: MessageName;
  value: WhatsAppMessage;
  fields: string[];
  templates: WhatsAppTemplate[];
  onChange: (m: WhatsAppMessage) => void;
}) {
  const { t } = useTranslation();
  const chosen = templates.find((x) => x.name === value.template && x.language === value.language);
  const label = t(`integrations.message.${name}`);
  return (
    <div className="flex flex-col gap-3 border-t border-line pt-4">
      <Switch label={label} checked={value.enabled} onChange={(enabled) => onChange({ ...value, enabled })} />
      {value.enabled && (
        <div className="flex flex-col gap-3 sm:pl-12">
          <Field label={t("integrations.template")}>
            {(p) => (
              <Select
                {...p}
                value={chosen ? keyOf(chosen) : ""}
                onChange={(e) => {
                  const next = templates.find((x) => keyOf(x) === e.target.value);
                  if (next) onChange({ enabled: true, template: next.name, language: next.language, params: Array.from({ length: next.blanks }, (_, i) => fields[i] ?? TEXT) });
                }}
              >
                <option value="" disabled>
                  {t("integrations.chooseTemplate")}
                </option>
                {templates.map((x) => (
                  <option key={keyOf(x)} value={keyOf(x)}>{`${x.name} (${x.language})`}</option>
                ))}
              </Select>
            )}
          </Field>
          {chosen && <p className="rounded-xl bg-subtle px-4 py-3 whitespace-pre-wrap">{chosen.text}</p>}
          {chosen &&
            value.params.map((param, i) => {
              const own = param.startsWith(TEXT);
              const set = (v: string) => onChange({ ...value, params: value.params.map((x, k) => (k === i ? v : x)) });
              const blank = `{{${i + 1}}}`;
              return (
                <div key={i} className="grid items-end gap-2 sm:grid-cols-2">
                  <Field label={t("integrations.blank", { blank })}>
                    {(p) => (
                      <Select {...p} value={own ? TEXT : param} onChange={(e) => set(e.target.value)}>
                        {fields.map((f) => (
                          <option key={f} value={f}>
                            {t(`integrations.field.${f}`)}
                          </option>
                        ))}
                        <option value={TEXT}>{t("integrations.ownWords")}</option>
                      </Select>
                    )}
                  </Field>
                  {own && (
                    <Input
                      aria-label={t("integrations.wordsFor", { blank })}
                      maxLength={290}
                      value={param.slice(TEXT.length)}
                      onChange={(e) => set(TEXT + e.target.value)}
                    />
                  )}
                </div>
              );
            })}
        </div>
      )}
    </div>
  );
}

function WhatsAppMessages({ wa }: { wa: WhatsAppState }) {
  const { t } = useTranslation();
  const toast = useToast();
  const refresh = useRefresh();
  const [messages, setMessages] = useState(wa.messages);
  const [team, setTeam] = useState(wa.team_number);
  const [optIn, setOptIn] = useState(wa.opt_in_confirmed);
  const [dirty, setDirty] = useState(false);
  const templates = useQuery({ queryKey: ["whatsapp-templates"], queryFn: listTemplates });
  const save = useMutation({
    mutationFn: () => saveMessages({ messages, team_number: team, opt_in_confirmed: optIn }),
    onSuccess: () => {
      setDirty(false);
      toast(t("integrations.saved"));
      refresh();
    },
  });
  const test = useMutation({ mutationFn: testMessage, onSuccess: () => toast(t("integrations.testSent")) });
  const on = MESSAGE_NAMES.filter((n) => messages[n].enabled);
  const edit = (fn: () => void) => {
    fn();
    setDirty(true);
  };
  if (templates.isPending) return <LoadingBlock rows={3} />;
  if (templates.isError) return <Notice tone="bad" lines={errorLines(templates.error)} />;
  return (
    <div className="flex flex-col gap-4">
      {templates.data.length === 0 && <Notice tone="info" lines={[t("integrations.noTemplates")]} />}
      {MESSAGE_NAMES.map((n) => (
        <MessageRow
          key={n}
          name={n}
          value={messages[n] ?? OFF}
          fields={wa.fields[n] ?? []}
          templates={templates.data}
          onChange={(m) => edit(() => setMessages((all) => ({ ...all, [n]: m })))}
        />
      ))}
      <div className="flex flex-col gap-4 border-t border-line pt-4">
        <Field label={t("integrations.teamNumber")} hint={t("integrations.teamHint")}>
          {(p) => <Input {...p} type="tel" value={team} onChange={(e) => edit(() => setTeam(e.target.value))} />}
        </Field>
        <Checkbox label={t("integrations.optIn")} checked={optIn} onChange={(e) => edit(() => setOptIn(e.target.checked))} />
      </div>
      <Notice tone="bad" lines={[save, test].flatMap((m) => (m.isError ? errorLines(m.error) : []))} />
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
          {t("integrations.save")}
        </Button>
        {!dirty &&
          wa.team_number &&
          on.map((n) => (
            <Button key={n} variant="secondary" onClick={() => test.mutate(n)} disabled={test.isPending}>
              {t("integrations.sendTestOf", { name: t(`integrations.short.${n}`) })}
            </Button>
          ))}
      </div>
    </div>
  );
}

/* ---------- one app ---------- */

function Settings({ it }: { it: IntegrationState }) {
  const { t } = useTranslation();
  const refresh = useRefresh();
  const patch = useMutation({ mutationFn: (b: { events?: EventType[]; include_phone?: boolean }) => updateApp(it.kind, b), onSuccess: refresh });
  if (it.kind === "whatsapp" && it.whatsapp) return <WhatsAppMessages wa={it.whatsapp} />;
  if (it.kind !== "google_sheets" && it.kind !== "slack") return null;
  return (
    <>
      <EventPicker
        value={it.events}
        options={it.kind === "slack" ? EVENT_TYPES : SHEET_EVENTS}
        onChange={(events) => events.length && patch.mutate({ events })}
      />
      <Switch
        label={t(it.kind === "slack" ? "integrations.slackPhone" : "integrations.fullPhone")}
        checked={it.include_phone}
        onChange={(include_phone) => patch.mutate({ include_phone })}
      />
      <Notice tone="bad" lines={patch.isError ? errorLines(patch.error) : []} />
    </>
  );
}

function Facts({ it }: { it: IntegrationState }) {
  const { t } = useTranslation();
  const facts: ReactNode[] = [];
  if (it.account_email && !it.whatsapp) facts.push(t("integrations.signedInAs", { email: it.account_email }));
  if (it.whatsapp) facts.push(`${it.whatsapp.verified_name} ${it.whatsapp.phone_number}`.trim());
  if (it.spreadsheet_url)
    facts.push(
      <a href={it.spreadsheet_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
        {t("integrations.openSheet")}
        <ExternalLink className="size-3.5" aria-hidden />
      </a>,
    );
  if (it.last_delivery_at) facts.push(t("integrations.lastSent", { at: dateTime(it.last_delivery_at) }));
  if (!facts.length) return null;
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1">
      {facts.map((f, i) => (
        <span key={i}>{f}</span>
      ))}
    </p>
  );
}

/** One app's own screen: connect it, or change its settings and see what was sent. */
export function AppScreen({ it, onBack, onActivity }: { it: IntegrationState; onBack: () => void; onActivity: (id: string) => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const refresh = useRefresh();
  const [confirm, setConfirm] = useState(false);
  const disconnect = useMutation({
    mutationFn: () => disconnectApp(it.kind),
    onSuccess: () => {
      toast(t("integrations.disconnected", { name: it.title }));
      refresh();
    },
  });
  // This screen replaced the tiles, and with them the button that was pressed.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (document.activeElement === document.body) heading.current?.focus();
  }, []);
  const live = it.status === "connected";
  const known = it.status !== "disconnected";
  const does = t(`integrations.does.${it.kind}`, { defaultValue: it.description }).split("\n");
  const hasSettings = it.kind === "whatsapp" || it.kind === "slack" || it.kind === "google_sheets";
  return (
    <div className="flex flex-col gap-5">
      <div>
        <Button size="sm" variant="ghost" icon={<ArrowLeft className="size-4" aria-hidden />} onClick={onBack}>
          {t("integrations.allApps")}
        </Button>
      </div>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex min-w-0 items-start gap-4">
            <AppLogo kind={it.kind} />
            <div className="min-w-0 text-sm">
              <h2 ref={heading} tabIndex={-1} className="flex flex-wrap items-center gap-2 text-lg font-semibold outline-none">
                {it.title}
                <StatusPill tone={live ? "ok" : known ? "bad" : "neutral"}>{t(`integrations.status.${it.status}`)}</StatusPill>
              </h2>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-muted">
                {does.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
              {known && (
                <div className="mt-3">
                  <Facts it={it} />
                </div>
              )}
            </div>
          </div>
          {known && (
            <Button variant="danger" size="sm" onClick={() => setConfirm(true)} disabled={disconnect.isPending}>
              {t("integrations.disconnect")}
            </Button>
          )}
        </div>
        <Notice tone="bad" className="mt-4" title={it.last_error ? t("integrations.problem") : undefined} lines={it.last_error ? [it.last_error] : []} />
        <Notice tone="bad" className="mt-4" lines={disconnect.isError ? errorLines(disconnect.error) : []} />
      </Card>
      {!live && (
        <Card title={t(known ? "integrations.connectAgain" : "integrations.guide.title")}>
          <div className="text-sm">
            <KeyForm
              it={it}
              onDone={() => {
                toast(t("integrations.nowConnected", { name: it.title }));
                refresh();
              }}
            />
          </div>
        </Card>
      )}
      <div className={cn("grid items-start gap-5", live && hasSettings && it.id && "lg:grid-cols-[3fr_2fr]")}>
        {live && hasSettings && (
          <Card title={t(it.kind === "whatsapp" ? "integrations.messages" : "integrations.settings")}>
            <div className="flex flex-col gap-4 text-sm">
              <Settings key={it.connected_at} it={it} />
            </div>
          </Card>
        )}
        {known && it.id && <RecentActivity integrationId={it.id} onAll={() => onActivity(it.id ?? "")} />}
      </div>
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        onConfirm={() => {
          disconnect.mutate();
          setConfirm(false);
        }}
        title={t("integrations.disconnectTitle", { name: it.title })}
        confirmLabel={t("integrations.disconnect")}
        danger
      >
        {t("integrations.disconnectBody")}
      </ConfirmDialog>
    </div>
  );
}
