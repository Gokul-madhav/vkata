import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { createAgent, getCatalog, listAgents, type AgentConfig, type AgentSummary, type Catalog } from "../../api/agents";
import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  ButtonLink,
  Card,
  DataTable,
  DetailList,
  ErrorState,
  LoadingBlock,
  Notice,
  PageHeader,
  PlanLink,
  StatusPill,
  Stepper,
  type Column,
} from "../../components/kit";
import { newAgentConfig, withoutBlankLines, withVoices } from "../../lib/agentDraft";
import { dateTime } from "../../lib/format";
import { PlanFull, useAgentRoom } from "../home/PlanFull";
import { BasicsSection, ComplianceSection, PersonaSection, RulesSection, useLanguageName, VoiceSection } from "./sections";

export function AgentsPage() {
  const { t } = useTranslation();
  const lang = useLanguageName();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const navigate = useNavigate();
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const newButton = canEdit && (
    <ButtonLink to="/agents/new" icon={<Plus className="size-4" aria-hidden />}>
      {t("agents.new")}
    </ButtonLink>
  );
  const columns: Column<AgentSummary>[] = [
    {
      key: "name",
      header: t("agents.agent"),
      optional: false,
      cell: (a) => (
        <div className="flex items-center gap-3">
          <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-control bg-accent-soft font-semibold text-ink">
            {a.name.charAt(0).toUpperCase()}
          </span>
          <div className="min-w-0">
            <Link to={`/agents/${a.id}`} className="font-medium hover:underline">
              {a.name}
            </Link>
            {a.description && <p className="line-clamp-1 text-xs text-muted">{a.description}</p>}
          </div>
        </div>
      ),
      csv: (a) => a.name,
    },
    {
      key: "languages",
      header: t("agents.languages"),
      hideBelow: "sm",
      cell: (a) => <span className="text-muted">{a.languages.map(lang).join(", ")}</span>,
      csv: (a) => a.languages.join(" "),
    },
    {
      key: "status",
      header: t("agents.status"),
      cell: (a) =>
        a.status === "published" ? (
          <span className="flex flex-wrap gap-1.5">
            <StatusPill tone="ok">{t("home.live")}</StatusPill>
            {a.has_unpublished_changes && <StatusPill tone="warn">{t("agents.unpublished")}</StatusPill>}
          </span>
        ) : (
          <StatusPill tone="neutral">{t("agents.draft")}</StatusPill>
        ),
      csv: (a) => (a.status === "published" ? `v${a.current_version_no}` : "draft"),
    },
    {
      key: "updated",
      header: t("agents.updated"),
      hideBelow: "md",
      cell: (a) => <span className="whitespace-nowrap text-muted">{dateTime(a.updated_at)}</span>,
      csv: (a) => a.updated_at,
    },
  ];
  return (
    <>
      <PageHeader title={t("agents.title")} subtitle={t("agents.subtitle")} actions={newButton} />
      <Card bodyClassName="p-0">
        <DataTable
          id="agents"
          caption={t("agents.title")}
          columns={columns}
          rows={agents.data?.items}
          rowKey={(a) => a.id}
          onRowClick={(a) => navigate(`/agents/${a.id}`)}
          loading={agents.isPending}
          error={agents.isError ? agents.error : undefined}
          onRetry={() => void agents.refetch()}
          empty={{ title: t("agents.emptyTitle"), body: t("agents.emptyBody"), action: newButton }}
        />
      </Card>
    </>
  );
}

const STEPS = ["basics", "persona", "voice", "rules", "compliance", "review"] as const;

function Wizard({ catalog }: { catalog: Catalog }) {
  const { t } = useTranslation();
  const lang = useLanguageName();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [config, setConfig] = useState<AgentConfig>(() => newAgentConfig(catalog));
  const set = (patch: Partial<AgentConfig>) => setConfig((c) => withVoices({ ...c, ...patch }, catalog));
  const create = useMutation({
    mutationFn: () => createAgent(name.trim(), withoutBlankLines(config)),
    onSuccess: async (agent) => {
      await qc.invalidateQueries({ queryKey: ["agents"] });
      navigate(`/agents/${agent.id}?tab=knowledge&created=1`);
    },
  });
  const props = { config, set, catalog };
  const canNext = step !== 0 || name.trim().length > 0;
  const key = STEPS[step] ?? "basics";
  return (
    <div className="flex flex-col gap-5">
      <Stepper steps={STEPS.map((s) => t(`agent.tabs.${s}`))} current={step} onStep={setStep} />
      <Card title={t(`agent.tabs.${key}`)}>
        <div className="flex flex-col gap-5">
          {key === "basics" && <BasicsSection {...props} name={name} setName={setName} />}
          {key === "persona" && <PersonaSection {...props} />}
          {key === "voice" && <VoiceSection {...props} />}
          {key === "rules" && <RulesSection {...props} />}
          {key === "compliance" && <ComplianceSection {...props} />}
          {key === "review" && (
            <div className="flex flex-col gap-4">
              <DetailList
                layout="rows"
                items={[
                  { label: t("agent.f.name"), value: name || "—" },
                  { label: t("agent.f.objective"), value: config.primary_objective || "—" },
                  { label: t("agents.languages"), value: config.languages.map(lang).join(", ") },
                  { label: t("agent.f.greeting"), value: config.greeting || "—" },
                  {
                    label: t("agent.f.rules"),
                    value: t("agents.rulesCount", { rules: config.conversation_rules.length, objections: config.objection_handling.length }),
                  },
                ]}
              />
              <Notice tone="info" lines={[t("agents.reviewNext")]} />
            </div>
          )}
        </div>
      </Card>
      <Notice tone="bad" title={create.isError ? t("agents.notCreated") : undefined} lines={create.isError ? errorLines(create.error) : []}>
        {create.isError && <PlanLink error={create.error} />}
      </Notice>
      <div className="flex justify-between gap-3">
        {step > 0 ? (
          <Button variant="secondary" onClick={() => setStep(step - 1)}>
            {t("common.back")}
          </Button>
        ) : (
          <ButtonLink to="/agents" variant="ghost">
            {t("common.cancel")}
          </ButtonLink>
        )}
        {step < STEPS.length - 1 ? (
          <Button disabled={!canNext} onClick={() => setStep(step + 1)}>
            {t("common.next")}
          </Button>
        ) : (
          <Button disabled={!name.trim() || create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? t("agents.creating") : t("agents.create")}
          </Button>
        )}
      </div>
    </div>
  );
}

export function AgentWizardPage() {
  const { t } = useTranslation();
  const catalog = useQuery({ queryKey: ["agent-catalog"], queryFn: getCatalog, staleTime: Infinity });
  const room = useAgentRoom();
  return (
    <div className="max-w-3xl">
      <PageHeader title={t("agents.new")} subtitle={t("agents.newSubtitle")} />
      {catalog.isPending || room.asking ? (
        <LoadingBlock rows={5} />
      ) : room.full ? (
        <PlanFull limit={room.limit} />
      ) : catalog.isError ? (
        <ErrorState error={catalog.error} onRetry={() => void catalog.refetch()} />
      ) : (
        <Wizard catalog={catalog.data} />
      )}
    </div>
  );
}
