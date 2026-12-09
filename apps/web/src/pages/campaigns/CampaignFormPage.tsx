import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { listAgents } from "../../api/agents";
import {
  createCampaign,
  getCampaign,
  updateCampaign,
  WEEKDAYS,
  type CampaignFields,
  type RetryOutcome,
} from "../../api/campaigns";
import { errorLines } from "../../api/client";
import { getReference, listNumbers } from "../../api/compliance";
import { listTags, PURPOSE_LABELS, type Purpose } from "../../api/contacts";
import { ErrorAlert } from "../../components/ui/Alert";
import { PageHeader, Panel } from "../../components/ui/Page";
import { Button, LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { TIME_ZONES } from "../settings/timezones";
import { DEFAULT_FIELDS, fieldsOf } from "./fields";

const RETRY_LABELS: Record<RetryOutcome, string> = { no_answer: "No answer", busy: "Busy", failed: "Failed" };

function toggle<T>(list: T[], item: T, on: boolean): T[] {
  return on ? [...new Set([...list, item])] : list.filter((x) => x !== item);
}

function CampaignForm({ initial, campaignId }: { initial: CampaignFields; campaignId?: string }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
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
      void queryClient.invalidateQueries({ queryKey: ["campaigns"] });
      queryClient.setQueryData(["campaign", c.id], c);
      void navigate(`/campaigns/${c.id}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const numberFits = (id: string | null) =>
    !id || (usable.find((n) => n.id === id)?.allowed_categories.includes(f.call_category) ?? true);

  return (
    <form onSubmit={submit} aria-label="Campaign" className="flex max-w-4xl flex-col gap-6">
      <Panel title="1. What and who" bodyClassName="flex flex-col gap-4">
        <TextField label="Campaign name" value={f.name} onChange={(e) => set("name", e.target.value)} required />
        <TextAreaField label="Notes" value={f.description} onChange={(e) => set("description", e.target.value)} rows={2} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            label="Agent"
            value={f.agent_id}
            onChange={(e) => set("agent_id", e.target.value)}
            required
            hint={
              agents.data && published.length === 0 ? (
                <>
                  No published agent yet. <Link to="/agents" className="underline">Publish one first.</Link>
                </>
              ) : (
                "Calls use the agent's latest published version, fixed when you save."
              )
            }
          >
            <option value="">Choose an agent…</option>
            {published.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} (v{a.current_version_no})
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Call type"
            value={f.call_category}
            onChange={(e) => set("call_category", e.target.value as Purpose)}
            hint="Promotional: offers and sales. Service: updates and follow-ups the person asked for."
          >
            {(Object.keys(PURPOSE_LABELS) as Purpose[]).map((p) => (
              <option key={p} value={p}>
                {PURPOSE_LABELS[p]}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Calling number"
            value={f.phone_number_id ?? ""}
            onChange={(e) => set("phone_number_id", e.target.value || null)}
            error={numberFits(f.phone_number_id) ? undefined : `This number cannot make ${f.call_category} calls.`}
            hint={usable.length === 0 ? "Add a calling number under Compliance." : undefined}
          >
            <option value="">Choose a number…</option>
            {usable.map((n) => (
              <option key={n.id} value={n.id}>
                {n.e164}
                {n.label ? ` · ${n.label}` : ""} ({n.allowed_categories.join("/") || "none"})
              </option>
            ))}
          </SelectField>
          {f.call_category === "promotional" && (
            <SelectField
              label="Subject of the offer"
              value={f.content_category ?? ""}
              onChange={(e) => set("content_category", e.target.value || null)}
              hint="People can block some subjects and still accept others."
            >
              <option value="">Choose…</option>
              {reference.data?.content_categories.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </SelectField>
          )}
        </div>
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium">Contacts to call</legend>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="audience"
              checked={f.audience.all}
              onChange={() => set("audience", { all: true, tags: [] })}
            />
            All contacts
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="audience"
              checked={!f.audience.all}
              onChange={() => set("audience", { all: false, tags: f.audience.tags })}
            />
            Contacts with any of these tags
          </label>
          {!f.audience.all && (
            <div className="flex flex-wrap gap-2 pl-6">
              {tags.data?.length === 0 && <p className="text-xs text-muted">No tags yet.</p>}
              {tags.data?.map((t) => (
                <label key={t.tag} className="flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-xs">
                  <input
                    type="checkbox"
                    checked={f.audience.tags.includes(t.tag)}
                    onChange={(e) => set("audience", { all: false, tags: toggle(f.audience.tags, t.tag, e.target.checked) })}
                  />
                  {t.tag} ({t.count})
                </label>
              ))}
            </div>
          )}
          <p className="text-xs text-muted">
            Only contacts with valid consent for this call type, not on the do-not-call list, are called.
          </p>
        </fieldset>
      </Panel>

      <Panel title="2. When" bodyClassName="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <SelectField label="Time zone" value={f.timezone} onChange={(e) => set("timezone", e.target.value)}>
            {TIME_ZONES.map((tz) => (
              <option key={tz} value={tz}>
                {tz}
              </option>
            ))}
          </SelectField>
          <TextField
            label="Call from"
            type="time"
            value={f.window_start}
            onChange={(e) => set("window_start", e.target.value)}
            hint={reference.data ? `Never before ${reference.data.platform_window.start}` : undefined}
          />
          <TextField
            label="Until"
            type="time"
            value={f.window_end}
            onChange={(e) => set("window_end", e.target.value)}
            hint={reference.data ? `Never after ${reference.data.platform_window.end}` : undefined}
          />
        </div>
        <fieldset className="flex flex-wrap gap-2">
          <legend className="mb-1 text-sm font-medium">Days</legend>
          {WEEKDAYS.map((d, i) => (
            <label key={d} className="flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-xs">
              <input
                type="checkbox"
                checked={f.weekdays.includes(i)}
                onChange={(e) => set("weekdays", toggle(f.weekdays, i, e.target.checked).sort((a, b) => a - b))}
              />
              {d}
            </label>
          ))}
        </fieldset>
      </Panel>

      <Panel title="3. Pace and retries" bodyClassName="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-4">
          <TextField
            label="Calls at once"
            type="number"
            min={1}
            max={100}
            value={f.max_concurrent}
            onChange={(e) => set("max_concurrent", Number(e.target.value))}
            hint="Your plan's limit also applies"
          />
          <TextField
            label="Attempts per contact"
            type="number"
            min={1}
            max={5}
            value={f.max_attempts}
            onChange={(e) => set("max_attempts", Number(e.target.value))}
          />
          <TextField
            label="Minutes between attempts"
            type="number"
            min={5}
            max={10080}
            value={f.retry_interval_min}
            onChange={(e) => set("retry_interval_min", Number(e.target.value))}
          />
          <TextField
            label="Priority"
            type="number"
            min={0}
            max={10}
            value={f.priority}
            onChange={(e) => set("priority", Number(e.target.value))}
            hint="Higher goes first when campaigns share capacity"
          />
        </div>
        <fieldset className="flex flex-wrap gap-3">
          <legend className="mb-1 text-sm font-medium">Try again when the call was</legend>
          {(Object.keys(RETRY_LABELS) as RetryOutcome[]).map((r) => (
            <label key={r} className="flex items-center gap-1.5 text-sm">
              <input
                type="checkbox"
                checked={f.retry_on.includes(r)}
                onChange={(e) => set("retry_on", toggle(f.retry_on, r, e.target.checked))}
              />
              {RETRY_LABELS[r]}
            </label>
          ))}
        </fieldset>
      </Panel>

      {save.isError && <ErrorAlert lines={errorLines(save.error)} />}
      <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-end gap-2 rounded-xl border border-line bg-surface/95 px-4 py-3 shadow-lg backdrop-blur">
        <LinkButton to={campaignId ? `/campaigns/${campaignId}` : "/campaigns"}>Cancel</LinkButton>
        <Button type="submit" variant="primary" disabled={save.isPending || !f.agent_id || !f.name.trim()}>
          {save.isPending ? "Saving…" : campaignId ? "Save changes" : "Save as draft"}
        </Button>
      </div>
    </form>
  );
}

export function CampaignFormPage() {
  const { campaignId } = useParams();
  const existing = useQuery({
    queryKey: ["campaign", campaignId],
    queryFn: () => getCampaign(campaignId ?? ""),
    enabled: Boolean(campaignId),
  });
  return (
    <section aria-labelledby="campaign-form-title" className="flex flex-col gap-6">
      <PageHeader
        id="campaign-form-title"
        back={campaignId ? { to: `/campaigns/${campaignId}`, label: "Campaign" } : { to: "/campaigns", label: "Campaigns" }}
        title={campaignId ? "Edit campaign" : "New campaign"}
        description="Who to call, with which agent, and when. You can review everything before it starts."
      />
      {!campaignId ? (
        <CampaignForm initial={DEFAULT_FIELDS} />
      ) : existing.isPending ? (
        <Skeleton className="h-64" />
      ) : existing.isError ? (
        <ErrorAlert lines={errorLines(existing.error)} />
      ) : existing.data.status !== "draft" ? (
        <ErrorAlert lines={["Only draft campaigns can be edited here. Pause or duplicate it instead."]} />
      ) : (
        <CampaignForm initial={fieldsOf(existing.data)} campaignId={campaignId} />
      )}
    </section>
  );
}
