import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, PhoneCall, PhoneIncoming, PlugZap, RefreshCw, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { atLeast } from "../../api/auth";
import { listCalls } from "../../api/calls";
import { errorLines } from "../../api/client";
import { getInbound, reconnectInbound, setInboundNumbers, type InboundState } from "../../api/inbound";
import { useAuth } from "../../auth/AuthProvider";
import { Button, EmptyState, ErrorState, LoadingBlock, Notice, StatusPill, cn, useToast } from "../../components/kit";
import { dateTime, seconds } from "../../lib/format";
import { callStatusTone, useValueLabel } from "../../lib/labels";
import { AddonCard } from "../settings/AddonCard";
import { Section, TabIntro, Tip } from "./layout";

function Numbers({ agentId, state, canEdit }: { agentId: string; state: InboundState; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toast = useToast();
  const mine = new Set(state.numbers.filter((n) => state.answering.includes(n.e164)).map((n) => n.id));
  const [picked, setPicked] = useState<Set<string>>(mine);
  const dirty = picked.size !== mine.size || [...picked].some((id) => !mine.has(id));
  const save = useMutation({
    mutationFn: () => setInboundNumbers(agentId, [...picked]),
    onSuccess: (s) => {
      qc.setQueryData(["inbound", agentId], s);
      toast(t("inbound.saved"), "ok");
    },
  });
  if (state.numbers.length === 0) {
    return (
      <EmptyState
        title={t("inbound.noNumbersTitle")}
        body={t("inbound.noNumbersText")}
        action={
          <Link to="/settings/compliance" className="text-sm font-medium text-accent hover:underline">
            {t("inbound.addNumber")}
          </Link>
        }
      />
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <fieldset className="flex flex-col gap-2">
        <legend className="sr-only">{t("inbound.numbersTitle")}</legend>
        {state.numbers.map((n) => {
          const on = picked.has(n.id);
          const other = n.answered_by && n.answered_by !== agentId && !mine.has(n.id) ? n.answered_by_name : null;
          const off = n.status !== "active";
          return (
            <label
              key={n.id}
              className={cn(
                "flex items-center gap-3 rounded-xl border px-4 py-3 transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/40",
                on ? "border-accent bg-accent-soft" : "border-line bg-surface",
                off || !canEdit ? "cursor-not-allowed opacity-60" : "cursor-pointer hover:border-accent/50",
              )}
            >
              <input
                type="checkbox"
                className="size-4 accent-[var(--vk-accent)]"
                checked={on}
                disabled={off || !canEdit}
                onChange={() =>
                  setPicked((p) => {
                    const next = new Set(p);
                    if (next.has(n.id)) next.delete(n.id);
                    else next.add(n.id);
                    return next;
                  })
                }
              />
              <span className="min-w-0 flex-1">
                <span className="font-mono text-sm font-medium">{n.e164}</span>
                {n.label && <span className="ml-2 text-sm text-muted">{n.label}</span>}
                <span className="block text-xs text-muted">
                  {off ? t("inbound.numberOff") : other ? t("inbound.answeredBy", { name: other }) : t("inbound.free")}
                </span>
              </span>
              {on && <PhoneIncoming className="size-4 text-accent" aria-hidden />}
            </label>
          );
        })}
      </fieldset>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? t("common.saving") : t("inbound.save")}
          </Button>
          {dirty && (
            <Button variant="ghost" onClick={() => setPicked(mine)}>
              {t("inbound.undo")}
            </Button>
          )}
        </div>
      )}
      <Tip>{t("inbound.moveTip")}</Tip>
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
    </div>
  );
}

function RecentCalls({ agentId }: { agentId: string }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const calls = useQuery({
    queryKey: ["calls", "inbound", agentId],
    queryFn: () => listCalls({ agent_id: agentId, direction: "inbound", page_size: 10 }),
    refetchInterval: 15_000,
  });
  if (calls.isPending) return <LoadingBlock rows={3} />;
  if (calls.isError) return <ErrorState error={calls.error} onRetry={() => void calls.refetch()} />;
  if (calls.data.items.length === 0) return <EmptyState title={t("inbound.callsEmptyTitle")} body={t("inbound.callsEmptyText")} />;
  return (
    <ul className="divide-y divide-line">
      {calls.data.items.map((c) => (
        <li key={c.id} className="flex items-center gap-3 py-2.5">
          <PhoneIncoming className="size-4 shrink-0 text-muted" aria-hidden />
          <div className="min-w-0 flex-1">
            <Link to={`/calls/${c.id}`} className="font-medium tabular-nums hover:underline">
              {c.contact_name || c.to_masked || t("inbound.hiddenCaller")}
            </Link>
            <div className="text-xs text-muted">
              {dateTime(c.queued_at)}
              {c.duration_s ? ` · ${seconds(c.duration_s)}` : ""}
            </div>
          </div>
          <StatusPill tone={callStatusTone(c.status)}>{label(c.status)}</StatusPill>
        </li>
      ))}
    </ul>
  );
}

/** Agent page tab: which numbers this agent answers, the phone-line connection, recent calls. */
export function InboundPanel({ agentId, canEdit }: { agentId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const { org } = useAuth();
  const qc = useQueryClient();
  const state = useQuery({ queryKey: ["inbound", agentId], queryFn: () => getInbound(agentId), enabled: canEdit });
  const reconnect = useMutation({
    mutationFn: () => reconnectInbound(agentId),
    onSuccess: (s) => qc.setQueryData(["inbound", agentId], s),
  });
  const intro = <TabIntro icon={<PhoneIncoming />} title={t("inbound.title")} text={t("inbound.intro")} />;
  if (!canEdit) {
    return (
      <>
        {intro}
        <Section icon={<PhoneCall />} title={t("inbound.callsTitle")}>
          <RecentCalls agentId={agentId} />
        </Section>
      </>
    );
  }
  if (state.isPending) return <LoadingBlock rows={4} />;
  if (state.isError) return <ErrorState error={state.error} onRetry={() => void state.refetch()} />;
  const s = state.data;
  const answering = s.answering.length > 0;
  const addonOk = !s.addon_required || s.addon_active;
  const live = answering && s.agent_published && s.connection.ok && addonOk;

  return (
    <div className="flex flex-col gap-5">
      {intro}
      <div className={cn("flex flex-col gap-2 rounded-card border p-4 sm:p-5", live ? "border-ok/30 bg-ok-bg/40" : "border-line bg-surface")}>
        <p className="flex items-center gap-2 font-semibold">
          <span aria-hidden className={cn("size-2.5 rounded-full", live ? "bg-ok" : "bg-line")} />
          {live ? t("inbound.liveOn", { numbers: s.answering.join(", ") }) : t("inbound.liveOff")}
        </p>
        <ul className="flex flex-col gap-1 text-[13px] text-muted">
          {!s.agent_published && <li>• {t("inbound.needPublish")}</li>}
          {!answering && <li>• {t("inbound.needNumber")}</li>}
          {answering && !s.connection.ok && <li>• {t("inbound.needConnect")}</li>}
          {!addonOk && <li>• {t("inbound.needAddon")}</li>}
        </ul>
        {live && !s.test_mode && <p className="text-[13px] text-muted">{t("inbound.howToTest", { number: s.answering[0] })}</p>}
      </div>

      <AddonCard code="inbound" canBuy={atLeast(org?.role ?? "viewer", "admin")} compact />

      <div className="grid items-start gap-5 xl:grid-cols-[3fr_2fr]">
        <Section icon={<PhoneIncoming />} title={t("inbound.numbersTitle")} hint={t("inbound.numbersHint")}>
          <Numbers key={s.answering.join(",")} agentId={agentId} state={s} canEdit={canEdit} />
        </Section>
        <Section
          icon={<PlugZap />}
          title={t("inbound.connectionTitle")}
          hint={t("inbound.connectionHint")}
          action={
            !s.test_mode && canEdit ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={reconnect.isPending}
                icon={<RefreshCw className={cn("size-4", reconnect.isPending && "animate-spin")} aria-hidden />}
                onClick={() => reconnect.mutate()}
              >
                {t("inbound.reconnect")}
              </Button>
            ) : undefined
          }
        >
          <p className={cn("flex items-start gap-2 text-sm", s.connection.ok ? "text-ok" : "text-warn")}>
            {s.connection.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden /> : <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />}
            {s.test_mode ? t("inbound.testMode") : s.connection.message}
          </p>
          {s.connection.checked_at && <p className="text-xs text-muted">{t("inbound.checked", { time: dateTime(s.connection.checked_at) })}</p>}
          {Object.entries(s.connection.failed).map(([n, why]) => (
            <p key={n} className="text-xs text-bad">
              {n}: {why}
            </p>
          ))}
          <Tip>{t("inbound.rulesTip")}</Tip>
          <Notice tone="bad" lines={reconnect.isError ? errorLines(reconnect.error) : []} />
        </Section>
      </div>

      <Section icon={<PhoneCall />} title={t("inbound.callsTitle")}>
        <RecentCalls agentId={agentId} />
      </Section>
    </div>
  );
}
