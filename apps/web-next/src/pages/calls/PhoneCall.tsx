import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Check, ChevronRight, Phone, RotateCcw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { listAgents } from "../../api/agents";
import { addTestNumber, formatDuration, LIVE_STATUSES, listTestNumbers, placeTestCall, removeTestNumber } from "../../api/calls";
import { ApiError, errorLines } from "../../api/client";
import { listNumbers } from "../../api/compliance";
import {
  Button,
  ButtonLink,
  Checkbox,
  Combobox,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  LoadingBlock,
  Notice,
  Select,
  cn,
} from "../../components/kit";
import { useValueLabel } from "../../lib/labels";
import { useCall } from "./CallDetail";
import { CallProblem } from "./CallProblem";

/** The last 10 digits: "98765 43210", "09876543210" and "+919876543210" are one number. */
const digits = (s: string) => s.replace(/\D/g, "").slice(-10);

const STEPS = ["dialling", "ringing", "talking", "ended"] as const;
function stepOf(status: string, answered: boolean): number {
  if (["queued", "validating", "initiating"].includes(status)) return 0;
  if (status === "ringing") return 1;
  if (["answered", "in_progress"].includes(status)) return 2;
  return answered ? 4 : -1;
}

/** One call as it happens: dialling, ringing, talking, ended, with the words as they arrive. */
function LiveCall({ callId, to, onAgain }: { callId: string; to: string; onAgain: () => void }) {
  const { t } = useTranslation();
  const label = useValueLabel();
  const call = useCall(callId);
  const end = useRef<HTMLDivElement>(null);
  const lines = call.data?.transcript.length ?? 0;
  useEffect(() => {
    if (lines) end.current?.scrollIntoView?.({ block: "nearest" });
  }, [lines]);

  if (call.isPending) return <LoadingBlock rows={3} />;
  if (call.isError) return <ErrorState error={call.error} onRetry={() => void call.refetch()} />;
  const c = call.data;
  const live = LIVE_STATUSES.includes(c.status);
  const step = stepOf(c.status, Boolean(c.answered_at));
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <span className={cn("grid size-11 shrink-0 place-items-center rounded-full", live ? "animate-pulse bg-accent text-accent-ink" : "bg-surface-2 text-muted")}>
          <Phone className="size-5" aria-hidden />
        </span>
        <div className="min-w-0" aria-live="polite">
          <p className="font-mono font-semibold">{to}</p>
          <p className="text-sm text-muted">
            {step === -1 ? label(c.status) : t(`phoneCall.now.${STEPS[Math.min(step, 3)]}`)}
            {c.duration_s != null && ` · ${formatDuration(c.duration_s)}`}
          </p>
        </div>
      </div>
      {step === -1 ? (
        <CallProblem call={c} />
      ) : (
        <ol className="grid grid-cols-4 gap-2 text-xs">
          {STEPS.map((s, i) => (
            <li key={s} aria-current={i === step ? "step" : undefined} className={cn("border-t-2 pt-2", i <= step ? "border-accent font-semibold" : "border-line text-muted")}>
              <span className="inline-flex items-center gap-1">
                {i < step && <Check className="size-3 text-accent" aria-hidden />}
                {t(`phoneCall.step.${s}`)}
              </span>
            </li>
          ))}
        </ol>
      )}
      {step >= 2 && (
        <div className="flex max-h-80 flex-col gap-2 overflow-y-auto rounded-card border border-line p-3" aria-label={t("call.transcript")}>
          {lines === 0 ? (
            <p className="text-sm text-muted">{t(live ? "phoneCall.wordsSoon" : "call.noTranscript")}</p>
          ) : (
            c.transcript.map((s) => (
              <div key={s.seq} className={cn("max-w-[85%] rounded-2xl px-3.5 py-2 text-sm", s.speaker === "agent" ? "self-start bg-surface-2" : "self-end bg-accent text-accent-ink")}>
                <span className="sr-only">{t(`call.speaker.${s.speaker}`, { defaultValue: s.speaker })}: </span>
                {s.text}
              </div>
            ))
          )}
          <div ref={end} />
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {!live && (
          <Button variant="secondary" onClick={onAgain} icon={<RotateCcw className="size-4" aria-hidden />}>
            {t("phoneCall.again")}
          </Button>
        )}
        <ButtonLink to={`/calls/${callId}`} variant={live ? "secondary" : "primary"} icon={<ArrowUpRight className="size-4" aria-hidden />}>
          {t(live ? "phoneCall.open" : "phoneCall.results")}
        </ButtonLink>
      </div>
    </div>
  );
}

/** The saved numbers: no consent tick needed each time. */
function SavedNumbers({ onUse }: { onUse: (e164: string) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["test-numbers"], queryFn: listTestNumbers });
  const remove = useMutation({
    mutationFn: removeTestNumber,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["test-numbers"] }),
  });
  const items = list.data ?? [];
  if (items.length === 0) return null;
  return (
    <details className="group rounded-card border border-line">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-medium select-none">
        <ChevronRight className="size-4 text-muted transition-transform group-open:rotate-90" aria-hidden />
        {t("phoneCall.saved", { count: items.length })}
      </summary>
      <ul className="divide-y divide-line border-t border-line">
        {items.map((n) => (
          <li key={n.id} className="flex items-center gap-2 px-4 py-2 text-sm">
            <button type="button" className="min-w-0 flex-1 text-left hover:text-accent" onClick={() => onUse(n.e164)}>
              <span className="font-mono font-medium">{n.e164}</span>
              {n.label && <span className="ml-2 text-muted">{n.label}</span>}
            </button>
            <IconButton label={t("testCall.removeNumber", { number: n.e164 })} disabled={remove.isPending} onClick={() => remove.mutate(n.id)}>
              <Trash2 className="size-4" aria-hidden />
            </IconButton>
          </li>
        ))}
      </ul>
      <Notice tone="bad" className="m-3" lines={remove.isError ? errorLines(remove.error) : []} />
    </details>
  );
}

/** Ring any phone with an agent, now, and follow the call. A number that isn't saved needs a tick
 * that the person agreed. The api runs the normal compliance checks. `agentId` fixes the agent. */
export function PhoneCallPanel({ agentId }: { agentId?: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const saved = useQuery({ queryKey: ["test-numbers"], queryFn: listTestNumbers });
  const [picked, setPicked] = useState("");
  const [numberId, setNumberId] = useState("");
  const [to, setTo] = useState("");
  const [agreed, setAgreed] = useState(false);
  const published = (agents.data?.items ?? []).filter((a) => a.current_version_no != null && (!agentId || a.id === agentId));
  const active = (numbers.data ?? []).filter((n) => n.status === "active");
  const known = digits(to).length === 10 && (saved.data ?? []).some((n) => digits(n.e164) === digits(to));
  const agent = agentId ?? (picked || published[0]?.id || "");

  const call = useMutation({
    mutationFn: () => placeTestCall({ agent_id: agent, to: to.trim(), phone_number_id: numberId || null, consent_confirmed: known || agreed }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["calls"] }),
  });
  const save = useMutation({
    mutationFn: () => addTestNumber({ number: to.trim(), label: "", consent_note: "", consent_confirmed: agreed }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["test-numbers"] }),
  });

  const noNumber = numbers.isSuccess && active.length === 0;
  const fix = (
    <ButtonLink to="/settings/compliance" variant="secondary" size="sm" className="mt-2">
      {t("phoneCall.fix")}
    </ButtonLink>
  );

  if (call.isSuccess) return <LiveCall callId={call.data.id} to={to.trim()} onAgain={call.reset} />;
  if (agents.isPending) return <LoadingBlock rows={3} />;
  if (agents.isError) return <ErrorState error={agents.error} onRetry={() => void agents.refetch()} />;
  if (published.length === 0)
    return (
      <EmptyState
        title={t("testCall.needAgent")}
        body={t("phoneCall.publishWhy")}
        action={
          <ButtonLink to={agentId ? `/agents/${agentId}` : "/agents"} variant="secondary">
            {t(agentId ? "phoneCall.openAgent" : "testCall.goAgents")}
          </ButtonLink>
        }
      />
    );
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        call.mutate();
      }}
    >
      <Combobox
        label={t("testCall.to")}
        value={to}
        onChange={(v) => {
          setTo(v);
          setAgreed(false); // the tick is about one person
        }}
        inputMode="tel"
        placeholder="98765 43210"
        hint={t("phoneCall.anyNumber")}
        options={(saved.data ?? []).map((n) => ({ value: n.e164, label: n.label }))}
      />
      {!agentId && (
        <Field label={t("testCall.agent")}>
          {(p) => (
            <Select {...p} value={agent} onChange={(e) => setPicked(e.target.value)}>
              {published.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      {active.length > 1 && (
        <Field label={t("testCall.from")}>
          {(p) => (
            <Select {...p} value={numberId} onChange={(e) => setNumberId(e.target.value)}>
              <option value="">{t("testCall.auto")}</option>
              {active.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.e164} {n.label ? `· ${n.label}` : ""}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      {!known && (
        <div className="rounded-card bg-surface-2/60 p-4">
          <Checkbox label={t("phoneCall.agreed")} checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
        </div>
      )}
      {noNumber && !call.isError && <Notice tone="warn" title={t("phoneCall.noNumber")} lines={[t("phoneCall.noNumberBody")]}>{fix}</Notice>}
      <Notice tone="bad" title={call.isError ? t("testCall.notPlaced") : undefined} lines={call.isError ? errorLines(call.error) : []}>
        {call.error instanceof ApiError && call.error.code === "call_not_allowed" && fix}
      </Notice>
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={call.isPending || digits(to).length < 10 || !(known || agreed)} icon={<Phone className="size-4" aria-hidden />}>
          {call.isPending ? t("testCall.placing") : t("phoneCall.call")}
        </Button>
        {!known && agreed && digits(to).length === 10 && (
          <Button variant="ghost" disabled={save.isPending} onClick={() => save.mutate()}>
            {t("phoneCall.save")}
          </Button>
        )}
      </div>
      <SavedNumbers
        onUse={(n) => {
          setTo(n);
          setAgreed(false);
        }}
      />
    </form>
  );
}
