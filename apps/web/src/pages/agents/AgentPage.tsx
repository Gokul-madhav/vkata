import { dateTime } from "../../lib/format";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";

import {
  deleteAgent,
  getAgent,
  getCatalog,
  getPromptPreview,
  getVersion,
  LANGUAGE_LABELS,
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
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button, LinkButton } from "../../components/ui/Button";
import { Icon } from "../../components/ui/Icon";
import { PageHeader, Panel } from "../../components/ui/Page";
import { Skeleton } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { tabId } from "../../components/ui/tabId";
import { Tabs } from "../../components/ui/Tabs";
import { KnowledgePanel } from "../knowledge/KnowledgePanel";
import {
  BasicsSection,
  ComplianceSection,
  PersonaSection,
  ProvidersSection,
  RulesSection,
  VoiceSection,
} from "./sections";
import { withVoices } from "./draft";

const TABS = [
  { key: "overview", label: "Overview" },
  { key: "persona", label: "Persona" },
  { key: "voice", label: "Language & voice" },
  { key: "rules", label: "Rules" },
  { key: "compliance", label: "Disclosures" },
  { key: "providers", label: "Providers" },
  { key: "knowledge", label: "Knowledge" },
  { key: "versions", label: "Versions" },
] as const;
type TabKey = (typeof TABS)[number]["key"];
const EDIT_TABS: TabKey[] = ["overview", "persona", "voice", "rules", "compliance", "providers"];


function PublishPanel({ agent, onDone }: { agent: Agent; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const publish = useMutation({
    mutationFn: () => publishAgent(agent.id, note.trim()),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["agent", agent.id] });
      await queryClient.invalidateQueries({ queryKey: ["agents"] });
      await queryClient.invalidateQueries({ queryKey: ["versions", agent.id] });
      onDone();
    },
  });
  return (
    <Panel className="max-w-4xl border-accent/40 bg-accent/5" bodyClassName="flex flex-col gap-3">
      <h2 className="text-[15px] font-semibold">Publish version {(agent.current_version?.version_no ?? 0) + 1}</h2>
      <p className="text-sm text-muted">
        Publishing freezes the current draft. Campaigns use a published version, so later edits never change a running campaign.
      </p>
      {agent.publish_problems.length > 0 ? (
        <ErrorAlert lines={agent.publish_problems} title="Fix these first" />
      ) : (
        <>
          <TextField label="What changed? (optional)" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          {publish.isError && <ErrorAlert lines={errorLines(publish.error)} />}
          <div className="flex gap-2">
            <Button variant="primary" disabled={publish.isPending} onClick={() => publish.mutate()}>
              {publish.isPending ? "Publishing…" : "Publish"}
            </Button>
            <Button onClick={onDone}>Cancel</Button>
          </div>
        </>
      )}
    </Panel>
  );
}

function Overview({ agent, canEdit }: { agent: Agent; canEdit: boolean }) {
  const [show, setShow] = useState(false);
  const prompt = useQuery({
    queryKey: ["prompt", agent.id, agent.draft_revision],
    queryFn: () => getPromptPreview(agent.id),
    enabled: show,
  });
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">
        <dt className="text-muted">Published version</dt>
        <dd>
          {agent.current_version
            ? `v${agent.current_version.version_no}, ${dateTime(agent.current_version.published_at)}`
            : "Not published yet"}
        </dd>
        <dt className="text-muted">Languages</dt>
        <dd>{agent.config.languages.map((l) => LANGUAGE_LABELS[l]).join(", ")}</dd>
        <dt className="text-muted">Conversation model</dt>
        <dd>{agent.config.providers.llm.model}</dd>
      </dl>
      {agent.publish_problems.length > 0 && canEdit && (
        <Alert tone="warn" title="Before you can publish">
          <ul className="list-disc pl-4">
            {agent.publish_problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </Alert>
      )}
      <div>
        <Button onClick={() => setShow(!show)} aria-expanded={show}>
          {show ? "Hide" : "Show"} the instructions the AI gets
        </Button>
      </div>
      {show &&
        (prompt.isPending ? (
          <Skeleton className="h-40" />
        ) : prompt.isError ? (
          <ErrorAlert lines={errorLines(prompt.error)} />
        ) : (
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-xs">
            {prompt.data.system_prompt}
          </pre>
        ))}
    </div>
  );
}

function Versions({ agent, canEdit }: { agent: Agent; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const versions = useQuery({ queryKey: ["versions", agent.id], queryFn: () => listVersions(agent.id) });
  const [open, setOpen] = useState<string | null>(null);
  const detail = useQuery({
    queryKey: ["version", agent.id, open],
    queryFn: () => getVersion(agent.id, open ?? ""),
    enabled: open !== null,
  });
  const restore = useMutation({
    mutationFn: (versionId: string) => restoreVersion(agent.id, versionId),
    onSuccess: (updated) => queryClient.setQueryData(["agent", agent.id], updated),
  });
  if (versions.isPending) return <Skeleton className="h-24" />;
  if (versions.isError) return <ErrorAlert lines={errorLines(versions.error)} />;
  if (versions.data.items.length === 0) return <p className="text-sm text-muted">No published versions yet.</p>;
  return (
    <div className="flex flex-col gap-3">
      {restore.isSuccess && <Alert tone="ok">Copied into the draft. Review it, then publish.</Alert>}
      {restore.isError && <ErrorAlert lines={errorLines(restore.error)} />}
      <ul className="divide-y divide-line rounded-lg border border-line">
        {versions.data.items.map((v) => (
          <li key={v.id} className="flex flex-col gap-2 px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">v{v.version_no}</span>
              {agent.current_version?.id === v.id && <Badge tone="ok">Current</Badge>}
              <span className="text-xs text-muted">{dateTime(v.published_at)}</span>
              <span className="min-w-0 flex-1 truncate text-sm">{v.note}</span>
              <Button size="sm" onClick={() => setOpen(open === v.id ? null : v.id)} aria-expanded={open === v.id}>
                {open === v.id ? "Hide" : "View"}
              </Button>
              {canEdit && (
                <Button size="sm" disabled={restore.isPending} onClick={() => restore.mutate(v.id)}>
                  Copy into draft
                </Button>
              )}
            </div>
            {open === v.id && (
              detail.isPending ? <Skeleton className="h-24" /> : detail.isError ? <ErrorAlert lines={errorLines(detail.error)} /> : (
                <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-xs">
                  {detail.data.system_prompt}
                </pre>
              )
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Editor({ agent, catalog }: { agent: Agent; catalog: Catalog }) {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const canDelete = org ? atLeast(org.role, "admin") : false;
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.key === params.get("tab"))?.key ?? "overview") as TabKey;
  const [name, setName] = useState(agent.name);
  const [config, setConfig] = useState<AgentConfig>(agent.config);
  const [publishing, setPublishing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const dirty = name !== agent.name || JSON.stringify(config) !== JSON.stringify(agent.config);

  const save = useMutation({
    mutationFn: () => updateAgent(agent.id, { name: name.trim(), config, expected_revision: agent.draft_revision }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(["agent", agent.id], updated);
      setName(updated.name);
      setConfig(updated.config);
      await queryClient.invalidateQueries({ queryKey: ["agents"] });
    },
  });
  const remove = useMutation({
    mutationFn: () => deleteAgent(agent.id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["agents"] });
      navigate("/agents");
    },
  });
  const set = (patch: Partial<AgentConfig>) => setConfig((c) => withVoices({ ...c, ...patch }, catalog));
  const props = { config, set, catalog, disabled: !canEdit };
  const conflict = save.error instanceof ApiError && save.error.code === "draft_conflict";

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        id="agent-title"
        back={{ to: "/agents", label: "All agents" }}
        title={agent.name}
        badges={
          <>
            {agent.current_version ? <Badge tone="ok">v{agent.current_version.version_no} live</Badge> : <Badge tone="neutral">Draft</Badge>}
            {agent.current_version && agent.has_unpublished_changes && <Badge tone="warn">Unpublished edits</Badge>}
          </>
        }
        meta={agent.description || undefined}
        actions={
          canEdit && (
            <>
              <LinkButton to={`/agents/${agent.id}/test`}>
                <Icon name="flask" />
                Test console
              </LinkButton>
              <Button variant="primary" disabled={dirty || !agent.has_unpublished_changes} onClick={() => setPublishing(true)}
                title={dirty ? "Save your changes first" : undefined}>
                Publish
              </Button>
            </>
          )
        }
      />
      {params.get("created") && <Alert tone="ok">Agent created as a draft. Add knowledge, try it in the test console, then publish.</Alert>}
      {publishing && <PublishPanel agent={agent} onDone={() => setPublishing(false)} />}
      <Tabs label="Agent settings" items={[...TABS]} active={tab} onChange={(key) => setParams({ tab: key })} />
      <div role="tabpanel" id={`${tabId(tab)}-panel`} aria-labelledby={tabId(tab)}>
        {EDIT_TABS.includes(tab) ? (
          <Panel className="max-w-4xl" bodyClassName="flex flex-col gap-5">
            {tab === "overview" && (
              <>
                <BasicsSection {...props} name={name} setName={setName} />
                <Overview agent={agent} canEdit={canEdit} />
              </>
            )}
            {tab === "persona" && <PersonaSection {...props} />}
            {tab === "voice" && <VoiceSection {...props} />}
            {tab === "rules" && <RulesSection {...props} />}
            {tab === "compliance" && <ComplianceSection {...props} />}
            {tab === "providers" && <ProvidersSection {...props} />}
          </Panel>
        ) : tab === "knowledge" ? (
          <KnowledgePanel agentId={agent.id} canEdit={canEdit} />
        ) : (
          <Panel title="Published versions" className="max-w-4xl">
            <Versions agent={agent} canEdit={canEdit} />
          </Panel>
        )}
      </div>
      {canEdit && EDIT_TABS.includes(tab) && (
        <div className="sticky bottom-3 z-10 flex max-w-4xl flex-wrap items-center gap-3 rounded-xl border border-line bg-surface/95 px-4 py-3 shadow-lg backdrop-blur">
          <Button variant="primary" disabled={!dirty || !name.trim() || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? "Saving…" : "Save draft"}
          </Button>
          {dirty && (
            <Button onClick={() => { setName(agent.name); setConfig(agent.config); save.reset(); }}>
              Discard changes
            </Button>
          )}
          <span className="text-sm text-muted">{dirty ? "Unsaved changes" : "All changes saved"}</span>
          {canDelete && !dirty && (
            confirmDelete ? (
              <span className="ml-auto flex gap-2">
                <Button variant="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>Delete agent</Button>
                <Button onClick={() => setConfirmDelete(false)}>Keep</Button>
              </span>
            ) : (
              <Button className="ml-auto" onClick={() => setConfirmDelete(true)}>Delete…</Button>
            )
          )}
        </div>
      )}
      {save.isError && (
        <ErrorAlert
          lines={conflict ? ["Someone else changed this agent. Reload the page to see their changes (yours are not saved)."] : errorLines(save.error)}
          title="Not saved"
        />
      )}
      {remove.isError && <ErrorAlert lines={errorLines(remove.error)} />}
    </div>
  );
}

export function AgentPage() {
  const { agentId = "" } = useParams();
  const agent = useQuery({ queryKey: ["agent", agentId], queryFn: () => getAgent(agentId) });
  const catalog = useQuery({ queryKey: ["agent-catalog"], queryFn: getCatalog, staleTime: Infinity });
  return (
    <section aria-labelledby="agent-title" className="flex flex-col gap-4">
      {agent.isPending || catalog.isPending ? (
        <Skeleton className="h-64" />
      ) : agent.isError || catalog.isError ? (
        <ErrorAlert lines={errorLines(agent.error ?? catalog.error)} />
      ) : (
        // key: reset local edits when the server copy changes revision (save, restore, reload)
        <Editor key={`${agent.data.id}:${agent.data.draft_revision}`} agent={agent.data} catalog={catalog.data} />
      )}
    </section>
  );
}
