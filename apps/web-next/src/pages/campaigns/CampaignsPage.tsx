import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { listAgents } from "../../api/agents";
import { atLeast } from "../../api/auth";
import {
  createCampaign,
  getCampaign,
  listCampaigns,
  updateCampaign,
  type CampaignFields,
  type CampaignSummary,
  type RetryOutcome,
} from "../../api/campaigns";
import { errorLines } from "../../api/client";
import { getReference, listNumbers } from "../../api/compliance";
import { listTags, type Purpose } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  ButtonLink,
  Card,
  Checkbox,
  DataTable,
  DetailList,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  Select,
  SegmentedControl,
  Stepper,
  Textarea,
  type Column,
} from "../../components/kit";
import { DEFAULT_FIELDS, fieldsOf } from "../../lib/fields";
import { clockTime } from "../../lib/format";
import { collectRows } from "../../lib/exportRows";
import { TIME_ZONES } from "../../lib/timezones";
import { PURPOSES } from "../contacts/ContactsPage";
import { CampaignStatusPill, ProgressBar } from "./parts";

export const WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const RETRY: RetryOutcome[] = ["no_answer", "busy", "failed"];

function toggle<T>(list: T[], item: T, on: boolean): T[] {
  return on ? [...new Set([...list, item])] : list.filter((x) => x !== item);
}

export function CampaignsPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const navigate = useNavigate();
  const campaigns = useQuery({
    queryKey: ["campaigns"],
    queryFn: () => listCampaigns(),
    refetchInterval: (q) => (q.state.data?.items.some((c) => ["running", "stopping", "scheduled"].includes(c.status)) ? 5000 : false),
  });
  const newButton = canEdit && (
    <ButtonLink to="/campaigns/new" icon={<Plus className="size-4" aria-hidden />}>
      {t("campaigns.new")}
    </ButtonLink>
  );
  const columns: Column<CampaignSummary>[] = [
    {
      key: "name",
      header: t("campaigns.campaign"),
      optional: false,
      cell: (c) => (
        <>
          <Link to={`/campaigns/${c.id}`} className="font-medium hover:underline">
            {c.name}
          </Link>
          <p className="text-xs text-muted">
            {t(`contacts.purpose.${c.call_category}`)} · {c.agent_name}
            {c.agent_version_no ? ` v${c.agent_version_no}` : ""}
          </p>
        </>
      ),
      csv: (c) => c.name,
    },
    { key: "status", header: t("campaigns.status"), cell: (c) => <CampaignStatusPill status={c.status} />, csv: (c) => c.status },
    {
      key: "progress",
      header: t("campaigns.progress"),
      hideBelow: "md",
      className: "w-2/5",
      cell: (c) => (c.progress.total > 0 ? <ProgressBar progress={c.progress} /> : <span className="text-muted">—</span>),
      csv: (c) => `${c.progress.done}/${c.progress.total}`,
    },
  ];
  return (
    <>
      <PageHeader title={t("campaigns.title")} subtitle={t("campaigns.subtitle")} actions={newButton} />
      <Card bodyClassName="p-0">
        <DataTable
          id="campaigns"
          caption={t("campaigns.title")}
          columns={columns}
          rows={campaigns.data?.items}
          rowKey={(c) => c.id}
          onRowClick={(c) => navigate(`/campaigns/${c.id}`)}
          exportName={canEdit ? "campaigns" : undefined}
          exportAll={() =>
            collectRows<CampaignSummary, string>(async (cursor) => {
              const p = await listCampaigns(cursor);
              return { items: p.items, next: p.next_cursor };
            })
          }
          loading={campaigns.isPending}
          error={campaigns.isError ? campaigns.error : undefined}
          onRetry={() => void campaigns.refetch()}
          empty={{ title: t("campaigns.emptyTitle"), body: t("campaigns.emptyBody"), action: newButton }}
        />
      </Card>
    </>
  );
}

const STEPS = ["who", "when", "pace", "review"] as const;

function CampaignWizard({ initial, campaignId }: { initial: CampaignFields; campaignId?: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [f, setF] = useState<CampaignFields>(initial);
  const set = <K extends keyof CampaignFields>(k: K, v: CampaignFields[K]) => setF((x) => ({ ...x, [k]: v }));
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers });
  const tags = useQuery({ queryKey: ["contact-tags"], queryFn: listTags });
  const reference = useQuery({ queryKey: ["compliance-reference"], queryFn: getReference });
  const published = agents.data?.items.filter((a) => a.status === "published") ?? [];
  const usable = numbers.data?.filter((n) => n.status === "active") ?? [];
  const save = useMutation({
    mutationFn: () => (campaignId ? updateCampaign(campaignId, f) : createCampaign(f)),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["campaigns"] });
      qc.setQueryData(["campaign", c.id], c);
      void navigate(`/campaigns/${c.id}`);
    },
  });
  const numberFits = !f.phone_number_id || (usable.find((n) => n.id === f.phone_number_id)?.allowed_categories.includes(f.call_category) ?? true);
  const whoOk = f.name.trim() !== "" && f.agent_id !== "" && numberFits && (f.audience.all || f.audience.tags.length > 0);
  const missing = [
    f.name.trim() === "" && t("campaignForm.need.name"),
    f.agent_id === "" && t("campaignForm.need.agent"),
    !numberFits && t("campaignForm.need.number"),
    !f.audience.all && f.audience.tags.length === 0 && t("campaignForm.need.audience"),
  ].filter((x): x is string => Boolean(x));
  const whenOk = f.weekdays.length > 0 && f.window_start < f.window_end;
  const canNext = [whoOk, whenOk, true, true][step] ?? true;
  const key = STEPS[step] ?? "who";
  const agent = published.find((a) => a.id === f.agent_id);
  const number = usable.find((n) => n.id === f.phone_number_id);
  const num = (k: "max_concurrent" | "max_attempts" | "retry_interval_min" | "priority", min: number, max: number) => (
    <Field label={t(`campaignForm.${k}`)} hint={t(`campaignForm.${k}Hint`, { defaultValue: "" }) || undefined}>
      {(p) => <Input {...p} type="number" min={min} max={max} value={f[k]} onChange={(e) => set(k, Number(e.target.value))} />}
    </Field>
  );

  return (
    <div className="flex max-w-4xl flex-col gap-5">
      <Stepper steps={STEPS.map((s) => t(`campaignForm.steps.${s}`))} current={step} onStep={setStep} />
      <Card title={t(`campaignForm.steps.${key}`)}>
        {key === "who" && (
          <div className="flex flex-col gap-4">
            <Field label={t("campaignForm.name")}>{(p) => <Input {...p} value={f.name} required onChange={(e) => set("name", e.target.value)} />}</Field>
            <Field label={t("campaignForm.notes")}>{(p) => <Textarea {...p} rows={2} value={f.description} onChange={(e) => set("description", e.target.value)} />}</Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("filters.agent")} hint={agents.data && published.length === 0 ? t("campaignForm.noAgent") : t("campaignForm.agentHint")}>
                {(p) => (
                  <Select {...p} value={f.agent_id} required onChange={(e) => set("agent_id", e.target.value)}>
                    <option value="">{t("campaignForm.chooseAgent")}</option>
                    {published.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name} (v{a.current_version_no})
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <Field label={t("campaignForm.callType")} hint={t("campaignForm.callTypeHint")}>
                {(p) => (
                  <Select {...p} value={f.call_category} onChange={(e) => set("call_category", e.target.value as Purpose)}>
                    {PURPOSES.map((x) => (
                      <option key={x} value={x}>
                        {t(`contacts.purpose.${x}`)}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <Field
                label={t("campaignForm.number")}
                error={numberFits ? undefined : t("campaignForm.numberCannot", { type: t(`contacts.purpose.${f.call_category}`) })}
                hint={usable.length === 0 ? t("campaignForm.addNumber") : undefined}
              >
                {(p) => (
                  <Select {...p} value={f.phone_number_id ?? ""} onChange={(e) => set("phone_number_id", e.target.value || null)}>
                    <option value="">{t("campaignForm.chooseNumber")}</option>
                    {usable.map((n) => (
                      <option key={n.id} value={n.id}>
                        {n.e164}
                        {n.label ? ` · ${n.label}` : ""} ({n.allowed_categories.join("/") || "—"})
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              {f.call_category === "promotional" && (
                <Field label={t("campaignForm.subject")} hint={t("campaignForm.subjectHint")}>
                  {(p) => (
                    <Select {...p} value={f.content_category ?? ""} onChange={(e) => set("content_category", e.target.value || null)}>
                      <option value="">{t("campaignForm.choose")}</option>
                      {reference.data?.content_categories.map((c) => (
                        <option key={c.key} value={c.key}>
                          {c.label}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
              )}
            </div>
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1.5 text-[13px] font-medium">{t("campaignForm.audience")}</legend>
              <SegmentedControl
                label={t("campaignForm.audience")}
                value={f.audience.all ? "all" : "tags"}
                onChange={(v) => set("audience", v === "all" ? { all: true, tags: [] } : { all: false, tags: f.audience.tags })}
                options={[
                  { value: "all", label: t("campaignForm.allContacts") },
                  { value: "tags", label: t("campaignForm.byTags") },
                ]}
              />
              {!f.audience.all && (
                <div className="flex flex-wrap gap-3 pt-1">
                  {tags.data?.length === 0 && <p className="text-xs text-muted">{t("campaignForm.noTags")}</p>}
                  {tags.data?.map((x) => (
                    <Checkbox
                      key={x.tag}
                      label={`${x.tag} (${x.count})`}
                      checked={f.audience.tags.includes(x.tag)}
                      onChange={(e) => set("audience", { all: false, tags: toggle(f.audience.tags, x.tag, e.target.checked) })}
                    />
                  ))}
                </div>
              )}
              <p className="text-xs text-muted">{t("campaignForm.audienceHint")}</p>
            </fieldset>
          </div>
        )}
        {key === "when" && (
          <div className="flex flex-col gap-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label={t("campaignForm.timezone")}>
                {(p) => (
                  <Select {...p} value={f.timezone} onChange={(e) => set("timezone", e.target.value)}>
                    {TIME_ZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <Field label={t("campaignForm.from")} hint={reference.data ? t("campaignForm.neverBefore", { time: reference.data.platform_window.start }) : undefined}>
                {(p) => <Input {...p} type="time" value={f.window_start} onChange={(e) => set("window_start", e.target.value)} />}
              </Field>
              <Field label={t("campaignForm.until")} hint={reference.data ? t("campaignForm.neverAfter", { time: reference.data.platform_window.end }) : undefined}>
                {(p) => <Input {...p} type="time" value={f.window_end} onChange={(e) => set("window_end", e.target.value)} />}
              </Field>
            </div>
            <fieldset className="flex flex-wrap gap-4">
              <legend className="mb-1.5 text-[13px] font-medium">{t("campaignForm.days")}</legend>
              {WEEKDAY_KEYS.map((d, i) => (
                <Checkbox
                  key={d}
                  label={t(`weekdays.${d}`)}
                  checked={f.weekdays.includes(i)}
                  onChange={(e) => set("weekdays", toggle(f.weekdays, i, e.target.checked).sort((a, b) => a - b))}
                />
              ))}
            </fieldset>
          </div>
        )}
        {key === "pace" && (
          <div className="flex flex-col gap-4">
            <div className="grid gap-4 sm:grid-cols-4">
              {num("max_concurrent", 1, 100)}
              {num("max_attempts", 1, 5)}
              {num("retry_interval_min", 5, 10080)}
              {num("priority", 0, 10)}
            </div>
            <fieldset className="flex flex-wrap gap-4">
              <legend className="mb-1.5 text-[13px] font-medium">{t("campaignForm.retryWhen")}</legend>
              {RETRY.map((r) => (
                <Checkbox key={r} label={t(`values.${r}`)} checked={f.retry_on.includes(r)} onChange={(e) => set("retry_on", toggle(f.retry_on, r, e.target.checked))} />
              ))}
            </fieldset>
          </div>
        )}
        {key === "review" && (
          <DetailList
            layout="rows"
            items={[
              { label: t("campaignForm.name"), value: f.name || "—" },
              { label: t("campaignForm.callType"), value: t(`contacts.purpose.${f.call_category}`) },
              { label: t("filters.agent"), value: agent ? `${agent.name} v${agent.current_version_no}` : "—" },
              { label: t("campaignForm.number"), value: number?.e164 ?? t("campaignForm.autoNumber") },
              { label: t("campaignForm.audience"), value: f.audience.all ? t("campaignForm.allContacts") : f.audience.tags.join(", ") },
              {
                label: t("campaign.hours"),
                value: `${clockTime(f.window_start)} – ${clockTime(f.window_end)} ${f.timezone}, ${f.weekdays.map((d) => t(`weekdays.${WEEKDAY_KEYS[d] ?? "mon"}`)).join(" ")}`,
              },
              { label: t("campaignForm.max_concurrent"), value: f.max_concurrent },
              { label: t("campaignForm.max_attempts"), value: f.max_attempts },
            ]}
          />
        )}
      </Card>
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
      {key === "who" && missing.length > 0 && (
        <p className="text-right text-[13px] text-muted">{t("campaignForm.need.line", { list: missing.join(", ") })}</p>
      )}
      <div className="flex justify-between gap-3">
        {step > 0 ? (
          <Button variant="secondary" onClick={() => setStep(step - 1)}>
            {t("common.back")}
          </Button>
        ) : (
          <ButtonLink to={campaignId ? `/campaigns/${campaignId}` : "/campaigns"} variant="ghost">
            {t("common.cancel")}
          </ButtonLink>
        )}
        {step < STEPS.length - 1 ? (
          <Button disabled={!canNext} onClick={() => setStep(step + 1)}>
            {t("common.next")}
          </Button>
        ) : (
          <Button disabled={save.isPending || !whoOk || !whenOk} onClick={() => save.mutate()}>
            {save.isPending ? t("common.saving") : campaignId ? t("campaignForm.saveChanges") : t("campaignForm.saveDraft")}
          </Button>
        )}
      </div>
    </div>
  );
}

export function CampaignFormPage() {
  const { t } = useTranslation();
  const { campaignId } = useParams();
  const existing = useQuery({ queryKey: ["campaign", campaignId], queryFn: () => getCampaign(campaignId ?? ""), enabled: Boolean(campaignId) });
  return (
    <>
      <PageHeader title={campaignId ? t("campaignForm.edit") : t("campaigns.new")} subtitle={t("campaignForm.subtitle")} />
      {!campaignId ? (
        <CampaignWizard initial={DEFAULT_FIELDS} />
      ) : existing.isPending ? (
        <LoadingBlock rows={5} />
      ) : existing.isError ? (
        <ErrorState page error={existing.error} onRetry={() => void existing.refetch()} />
      ) : existing.data.status !== "draft" ? (
        <Notice tone="warn" lines={[t("campaignForm.onlyDraft")]} />
      ) : (
        <CampaignWizard initial={fieldsOf(existing.data)} campaignId={campaignId} />
      )}
    </>
  );
}
