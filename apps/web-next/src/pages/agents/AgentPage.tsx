import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams, useSearchParams } from "react-router";

import {
  deleteAgent,
  getAgent,
  getCatalog,
  getPromptPreview,
  getVersion,
  listVersions,
  publishAgent,
  restoreVersion,
  updateAgent,
  type Agent,
  type AgentConfig,
  type Catalog,
} from "../../api/agents";
import { atLeast } from "../../api/auth";
import { ApiError, errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  ButtonLink,
  Card,
  ConfirmDialog,
  DetailList,
  Dialog,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  StatusPill,
  Tabs,
} from "../../components/kit";
import { withVoices } from "../../lib/agentDraft";
import { dateTime } from "../../lib/format";
import { KnowledgePanel } from "./KnowledgePanel";
import { AssistantPanel } from "./AssistantPanel";
import { BasicsSection, ComplianceSection, FlowSection, PersonaSection, ProvidersSection, RulesSection, useLanguageName, VoiceSection } from "./sections";

const TABS = ["overview", "flow", "persona", "voice", "rules", "compliance", "providers", "knowledge", "versions"] as const;
type TabKey = (typeof TABS)[number];
const EDIT_TABS: TabKey[] = ["overview", "flow", "persona", "voice", "rules", "compliance", "providers"];

function PublishDialog({ agent, open, onClose }: { agent: Agent; open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const publish = useMutation({
    mutationFn: () => publishAgent(agent.id, note.trim()),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["agent", agent.id] }),
        qc.invalidateQueries({ queryKey: ["agents"] }),
        qc.invalidateQueries({ queryKey: ["versions", agent.id] }),
      ]);
      onClose();
    },
  });
  const problems = agent.publish_problems.length > 0;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("agent.publishN", { n: (agent.current_version?.version_no ?? 0) + 1 })}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          {!problems && (
            <Button disabled={publish.isPending} onClick={() => publish.mutate()}>
              {publish.isPending ? t("agent.publishing") : t("agent.publish")}
            </Button>
          )}
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm text-muted">{t("agent.publishHelp")}</p>
        {problems ? (
          <Notice tone="bad" title={t("agent.fixFirst")} lines={agent.publish_problems} />
        ) : (
          <Field label={t("agent.whatChanged")}>{(p) => <Input {...p} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}</Field>
        )}
        <Notice tone="bad" lines={publish.isError ? errorLines(publish.error) : []} />
      </div>
    </Dialog>
  );
}

function OverviewFacts({ agent, canEdit }: { agent: Agent; canEdit: boolean }) {
  const { t } = useTranslation();
  const lang = useLanguageName();
  const [show, setShow] = useState(false);
  const prompt = useQuery({
    queryKey: ["prompt", agent.id, agent.draft_revision],
    queryFn: () => getPromptPreview(agent.id),
    enabled: show,
  });
  return (
    <div className="flex flex-col gap-4 border-t border-line pt-5">
      <DetailList
        layout="rows"
        items={[
          {
            label: t("agent.published"),
            value: agent.current_version
              ? `v${agent.current_version.version_no}, ${dateTime(agent.current_version.published_at)}`
              : t("agent.notPublished"),
          },
          { label: t("agents.languages"), value: agent.config.languages.map(lang).join(", ") },
          { label: t("agent.f.provider_llm"), value: agent.config.providers.llm.model },
        ]}
      />
      {canEdit && <Notice tone="warn" title={agent.publish_problems.length ? t("agent.beforePublish") : undefined} lines={agent.publish_problems} />}
      <div>
        <Button variant="secondary" onClick={() => setShow(!show)} aria-expanded={show}>
          {show ? t("agent.hidePrompt") : t("agent.showPrompt")}
        </Button>
      </div>
      {show &&
        (prompt.isPending ? (
          <LoadingBlock rows={3} />
        ) : prompt.isError ? (
          <ErrorState error={prompt.error} />
        ) : (
          <pre className="max-h-96 overflow-auto rounded-control bg-surface-2 p-3 text-xs whitespace-pre-wrap">{prompt.data.system_prompt}</pre>
        ))}
    </div>
  );
}

function Versions({ agent, canEdit }: { agent: Agent; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const versions = useQuery({ queryKey: ["versions", agent.id], queryFn: () => listVersions(agent.id) });
  const [open, setOpen] = useState<string | null>(null);
  const detail = useQuery({
    queryKey: ["version", agent.id, open],
    queryFn: () => getVersion(agent.id, open ?? ""),
    enabled: open !== null,
  });
  const restore = useMutation({
    mutationFn: (versionId: string) => restoreVersion(agent.id, versionId),
    onSuccess: (updated) => qc.setQueryData(["agent", agent.id], updated),
  });
  if (versions.isPending) return <LoadingBlock rows={2} />;
  if (versions.isError) return <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />;
  if (versions.data.items.length === 0) return <p className="text-sm text-muted">{t("agent.noVersions")}</p>;
  return (
    <div className="flex flex-col gap-3">
      {restore.isSuccess && <Notice tone="ok" lines={[t("agent.restored")]} />}
      <Notice tone="bad" lines={restore.isError ? errorLines(restore.error) : []} />
      <ul className="divide-y divide-line rounded-card border border-line">
        {versions.data.items.map((v) => (
          <li key={v.id} className="flex flex-col gap-2 px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">v{v.version_no}</span>
              {agent.current_version?.id === v.id && <StatusPill tone="ok">{t("agent.current")}</StatusPill>}
              <span className="text-xs text-muted">{dateTime(v.published_at)}</span>
              <span className="min-w-0 flex-1 truncate text-sm">{v.note}</span>
              <Button size="sm" variant="secondary" onClick={() => setOpen(open === v.id ? null : v.id)} aria-expanded={open === v.id}>
                {open === v.id ? t("common.hide") : t("common.view")}
              </Button>
              {canEdit && (
                <Button size="sm" variant="secondary" disabled={restore.isPending} onClick={() => restore.mutate(v.id)}>
                  {t("agent.copyToDraft")}
                </Button>
              )}
            </div>
            {open === v.id &&
              (detail.isPending ? (
                <LoadingBlock rows={2} />
              ) : detail.isError ? (
                <ErrorState error={detail.error} />
              ) : (
                <pre className="max-h-80 overflow-auto rounded-control bg-surface-2 p-3 text-xs whitespace-pre-wrap">{detail.data.system_prompt}</pre>
              ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Editor({
  agent,
  catalog,
  onDirty,
  onAssistant,
}: {
  agent: Agent;
  catalog: Catalog;
  onDirty: (dirty: boolean) => void;
  onAssistant: () => void;
}) {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const canDelete = org ? atLeast(org.role, "admin") : false;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((k) => k === params.get("tab")) ?? "overview";
  const [name, setName] = useState(agent.name);
  const [config, setConfig] = useState<AgentConfig>(agent.config);
  const [publishing, setPublishing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const dirty = name !== agent.name || JSON.stringify(config) !== JSON.stringify(agent.config);
  useEffect(() => onDirty(dirty), [dirty, onDirty]);

  const save = useMutation({
    mutationFn: () => updateAgent(agent.id, { name: name.trim(), config, expected_revision: agent.draft_revision }),
    onSuccess: async (updated) => {
      qc.setQueryData(["agent", agent.id], updated);
      await qc.invalidateQueries({ queryKey: ["agents"] });
    },
  });
  const remove = useMutation({
    mutationFn: () => deleteAgent(agent.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["agents"] });
      navigate("/agents");
    },
  });
  const set = (patch: Partial<AgentConfig>) => setConfig((c) => withVoices({ ...c, ...patch }, catalog));
  const props = { config, set, catalog, disabled: !canEdit };
  const conflict = save.error instanceof ApiError && save.error.code === "draft_conflict";

  return (
    <>
      <PageHeader
        title={agent.name}
        subtitle={agent.description || undefined}
        actions={
          canEdit && (
            <>
              <Button variant="secondary" icon={<Sparkles className="size-4" aria-hidden />} onClick={onAssistant}>
                {t("builder.assistant.open")}
              </Button>
              <ButtonLink to={`/agents/${agent.id}/test`} variant="secondary" icon={<FlaskConical className="size-4" aria-hidden />}>
                {t("agent.testConsole")}
              </ButtonLink>
              <Button
                disabled={dirty || !agent.has_unpublished_changes}
                title={dirty ? t("agent.saveFirst") : undefined}
                onClick={() => setPublishing(true)}
              >
                {t("agent.publish")}
              </Button>
            </>
          )
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        {agent.current_version ? (
          <StatusPill tone="ok">{t("agent.live", { n: agent.current_version.version_no })}</StatusPill>
        ) : (
          <StatusPill tone="neutral">{t("agents.draft")}</StatusPill>
        )}
        {agent.current_version && agent.has_unpublished_changes && <StatusPill tone="warn">{t("agents.unpublished")}</StatusPill>}
      </div>
      {params.get("created") && <Notice tone="ok" className="mb-4" lines={[t("agent.created")]} />}
      <PublishDialog agent={agent} open={publishing} onClose={() => setPublishing(false)} />
      <Tabs
        label={t("agent.settings")}
        tabs={TABS.map((k) => ({ value: k, label: t(`agent.tabs.${k}`) }))}
        value={tab}
        onChange={(k) => setParams({ tab: k }, { replace: true })}
      >
        {EDIT_TABS.includes(tab) ? (
          <Card className="max-w-4xl">
            <div className="flex flex-col gap-5">
              {tab === "overview" && (
                <>
                  <BasicsSection {...props} name={name} setName={setName} />
                  <OverviewFacts agent={agent} canEdit={canEdit} />
                </>
              )}
              {tab === "flow" && <FlowSection {...props} />}
              {tab === "persona" && <PersonaSection {...props} />}
              {tab === "voice" && <VoiceSection {...props} />}
              {tab === "rules" && <RulesSection {...props} />}
              {tab === "compliance" && <ComplianceSection {...props} />}
              {tab === "providers" && <ProvidersSection {...props} />}
            </div>
          </Card>
        ) : tab === "knowledge" ? (
          <KnowledgePanel agentId={agent.id} canEdit={canEdit} />
        ) : (
          <Card title={t("agent.versions")} className="max-w-4xl">
            <Versions agent={agent} canEdit={canEdit} />
          </Card>
        )}
      </Tabs>
      {save.isError && (
        <Notice tone="bad" className="mt-4 max-w-4xl" title={t("agent.notSaved")} lines={conflict ? [t("agent.conflict")] : errorLines(save.error)} />
      )}
      <Notice tone="bad" className="mt-4 max-w-4xl" lines={remove.isError ? errorLines(remove.error) : []} />
      {canEdit && EDIT_TABS.includes(tab) && (
        <div className="sticky bottom-3 z-10 mt-4 flex max-w-4xl flex-wrap items-center gap-3 rounded-card border border-line bg-surface/95 px-4 py-3 shadow-lg backdrop-blur">
          <Button disabled={!dirty || !name.trim() || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? t("common.saving") : t("agent.saveDraft")}
          </Button>
          {dirty && (
            <Button
              variant="secondary"
              onClick={() => {
                setName(agent.name);
                setConfig(agent.config);
                save.reset();
              }}
            >
              {t("agent.discard")}
            </Button>
          )}
          <span className="text-sm text-muted" aria-live="polite">
            {dirty ? t("agent.unsaved") : t("agent.allSaved")}
          </span>
          {canDelete && !dirty && (
            <Button variant="ghost" className="ml-auto text-bad" onClick={() => setConfirmDelete(true)}>
              {t("agent.delete")}
            </Button>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        onConfirm={() => remove.mutate()}
        title={t("agent.deleteTitle", { name: agent.name })}
        confirmLabel={t("agent.delete")}
        danger
      >
        {t("agent.deleteBody")}
      </ConfirmDialog>
    </>
  );
}

export function AgentPage() {
  const { agentId = "" } = useParams();
  const agent = useQuery({ queryKey: ["agent", agentId], queryFn: () => getAgent(agentId) });
  const catalog = useQuery({ queryKey: ["agent-catalog"], queryFn: getCatalog, staleTime: Infinity });
  const [dirty, setDirty] = useState(false);
  const [assistant, setAssistant] = useState(false);
  if (agent.isPending || catalog.isPending) return <LoadingBlock rows={6} />;
  if (agent.isError || catalog.isError) return <ErrorState error={agent.error ?? catalog.error} onRetry={() => void agent.refetch()} />;
  // key: reset local edits when the server copy changes revision (save, restore, reload)
  return (
    <>
      <Editor
        key={`${agent.data.id}:${agent.data.draft_revision}`}
        agent={agent.data}
        catalog={catalog.data}
        onDirty={setDirty}
        onAssistant={() => setAssistant(true)}
      />
      <AssistantPanel agent={agent.data} dirty={dirty} open={assistant} onClose={() => setAssistant(false)} />
    </>
  );
}
