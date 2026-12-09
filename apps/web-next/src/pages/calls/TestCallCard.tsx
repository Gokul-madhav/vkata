import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Phone } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { listAgents } from "../../api/agents";
import { addTestNumber, listTestNumbers, placeTestCall, removeTestNumber } from "../../api/calls";
import { errorLines } from "../../api/client";
import { listNumbers } from "../../api/compliance";
import {
  Button,
  ButtonLink,
  Card,
  Checkbox,
  Combobox,
  EmptyState,
  ErrorState,
  Field,
  Input,
  Notice,
  Select,
} from "../../components/kit";

function TestNumbers({ onUse }: { onUse: (e164: string) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["test-numbers"], queryFn: listTestNumbers });
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [consent, setConsent] = useState(false);
  const add = useMutation({
    mutationFn: () =>
      addTestNumber({ number: number.trim(), label: label.trim(), consent_note: note.trim(), consent_confirmed: consent }),
    onSuccess: (n) => {
      setNumber("");
      setLabel("");
      setNote("");
      setConsent(false);
      void qc.invalidateQueries({ queryKey: ["test-numbers"] });
      onUse(n.e164);
    },
  });
  const remove = useMutation({
    mutationFn: removeTestNumber,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["test-numbers"] }),
  });
  const items = list.data ?? [];

  function submit(e: FormEvent) {
    e.preventDefault();
    add.mutate();
  }

  return (
    <details className="group border-t border-line">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3 text-sm font-medium text-muted select-none hover:text-ink">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" aria-hidden />
        {t("testCall.numbers", { count: items.length })}
        <span className="font-normal">· {t("testCall.numbersWho")}</span>
      </summary>
      <div className="flex flex-col gap-4 px-5 pb-5">
        <p className="text-sm text-muted">{t("testCall.numbersHelp")}</p>
        {list.isError ? (
          <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        ) : items.length > 0 ? (
          <ul className="divide-y divide-line rounded-card border border-line">
            {items.map((n) => (
              <li key={n.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-sm">
                <div className="min-w-0">
                  <span className="font-medium tabular-nums">{n.e164}</span>
                  {n.label && <span className="ml-2 text-muted">{n.label}</span>}
                  {n.consent_note && <p className="text-xs text-muted">{n.consent_note}</p>}
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => onUse(n.e164)}>
                    {t("testCall.use")}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => remove.mutate(n.id)}
                    disabled={remove.isPending}
                    aria-label={t("testCall.removeNumber", { number: n.e164 })}
                  >
                    {t("common.remove")}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          !list.isPending && <p className="text-sm text-muted">{t("testCall.noNumbers")}</p>
        )}
        <form onSubmit={submit} className="grid gap-4 rounded-card bg-surface-2/60 p-4 md:grid-cols-3">
          <Field label={t("testCall.phone")}>
            {(p) => (
              <Input {...p} placeholder="98765 43210" value={number} onChange={(e) => setNumber(e.target.value)} inputMode="tel" required />
            )}
          </Field>
          <Field label={t("testCall.name")}>
            {(p) => <Input {...p} value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} />}
          </Field>
          <Field label={t("testCall.howAgreed")}>
            {(p) => (
              <Input {...p} placeholder={t("testCall.howAgreedExample")} value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
            )}
          </Field>
          <div className="flex flex-col gap-3 md:col-span-3">
            <Notice tone="bad" title={add.isError ? t("testCall.notAdded") : undefined} lines={add.isError ? errorLines(add.error) : []} />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Checkbox label={t("testCall.consent")} checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <Button type="submit" disabled={add.isPending || !number.trim() || !consent}>
                {add.isPending ? t("testCall.adding") : t("testCall.add")}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </details>
  );
}

/** Place one test call through the same compliance gate and state machine as a campaign. */
export function TestCallCard() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const testNumbers = useQuery({ queryKey: ["test-numbers"], queryFn: listTestNumbers });
  const [agentId, setAgentId] = useState("");
  const [numberId, setNumberId] = useState("");
  const [to, setTo] = useState("");
  const published = (agents.data?.items ?? []).filter((a) => a.current_version_no != null);
  const active = (numbers.data ?? []).filter((n) => n.status === "active");
  const call = useMutation({
    mutationFn: () => placeTestCall({ agent_id: agentId || published[0]?.id || "", to: to.trim(), phone_number_id: numberId || null }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["calls"] });
      navigate(`/calls/${c.id}`);
    },
  });

  return (
    <Card title={t("testCall.title")} bodyClassName="p-0">
      <p className="px-5 pt-4 text-sm text-muted">{t("testCall.help")}</p>
      {published.length === 0 && !agents.isPending ? (
        <div className="p-5">
          <EmptyState
            title={t("testCall.needAgent")}
            action={
              <ButtonLink to="/agents" variant="secondary">
                {t("testCall.goAgents")}
              </ButtonLink>
            }
          />
        </div>
      ) : (
        <form
          className="flex flex-col gap-3 p-5"
          onSubmit={(e) => {
            e.preventDefault();
            call.mutate();
          }}
        >
          <div className="grid items-start gap-4 md:grid-cols-[1fr_1fr_1fr_auto]">
            <Field label={t("testCall.agent")}>
              {(p) => (
                <Select {...p} value={agentId} onChange={(e) => setAgentId(e.target.value)}>
                  {published.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} (v{a.current_version_no})
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t("testCall.from")} hint={active.length === 0 ? t("testCall.addNumberHint") : undefined}>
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
            <Combobox
              label={t("testCall.to")}
              value={to}
              onChange={setTo}
              inputMode="tel"
              placeholder="+91XXXXXXXXXX"
              hint={t("testCall.toHint")}
              options={(testNumbers.data ?? []).map((n) => ({ value: n.e164, label: n.label }))}
            />
            <Button type="submit" className="md:mt-[26px]" disabled={call.isPending || !to.trim()} icon={<Phone className="size-4" aria-hidden />}>
              {call.isPending ? t("testCall.placing") : t("testCall.call")}
            </Button>
          </div>
          <Notice tone="bad" title={call.isError ? t("testCall.notPlaced") : undefined} lines={call.isError ? errorLines(call.error) : []} />
        </form>
      )}
      <TestNumbers onUse={setTo} />
    </Card>
  );
}
