import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RingMeButton } from "./RingMe";
import {
  AudioLines,
  BookOpen,
  CheckCircle2,
  FileText,
  FlaskConical,
  Gauge,
  History,
  ListChecks,
  PhoneIncoming,
  PhoneOutgoing,
  Route,
  ShieldCheck,
  Smile,
  Sparkles,
  Target,
  Trash2,
  TriangleAlert,
  Undo2,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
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
import { useWidePage } from "../../app/pageWidth";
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
  StatusPill,
  Tabs,
  cn,
} from "../../components/kit";
import { usePageTour, type TourStep } from "../../app/tour";
import { withoutBlankLines, withVoices } from "../../lib/agentDraft";
import { dateTime } from "../../lib/format";
import { InboundPanel } from "./InboundPanel";
import { InstantPanel } from "./InstantPanel";
import { KnowledgePanel } from "./KnowledgePanel";
import { AssistantPanel } from "./AssistantPanel";
import { Section, TabIntro } from "./layout";
import { BasicsSection, ComplianceSection, FlowSection, PersonaSection, RulesSection, useLanguageName, VoiceSection } from "./sections";
import { greetingMismatch } from "../../lib/greeting";
import { GreetingWarning } from "./GreetingWarning";
import { HoursWarning } from "./HoursWarning";

const TABS = ["overview", "flow", "persona", "voice", "rules", "compliance", "knowledge", "instant", "incoming", "versions"] as const;
type TabKey = (typeof TABS)[number];
const EDIT_TABS: TabKey[] = ["overview", "flow", "persona", "voice", "rules", "compliance"];
const TAB_ICONS: Record<TabKey, ReactNode> = {
  overview: <Target className="size-4" aria-hidden />,
  flow: <Route className="size-4" aria-hidden />,
  persona: <Smile className="size-4" aria-hidden />,
  voice: <AudioLines className="size-4" aria-hidden />,
  rules: <ListChecks className="size-4" aria-hidden />,
  compliance: <ShieldCheck className="size-4" aria-hidden />,
  knowledge: <BookOpen className="size-4" aria-hidden />,
  instant: <PhoneOutgoing className="size-4" aria-hidden />,
  incoming: <PhoneIncoming className="size-4" aria-hidden />,
  versions: <History className="size-4" aria-hidden />,
};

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
          <>
            <GreetingWarning greeting={agent.config.greeting} language={agent.config.languages[0]} />
            {open && <HoursWarning agent={agent} />}
            <Field label={t("agent.whatChanged")}>{(p) => <Input {...p} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}</Field>
          </>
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
  const problems = agent.publish_problems;
  // Ready to publish, but the greeting is in another language or the opening hours differ: no green "all set".
  const mixed = greetingMismatch(agent.config.greeting, agent.config.languages[0]) || !!agent.hours_differ?.length;
  return (
    <div className="flex flex-col gap-5">
      <Section icon={<Gauge />} title={t("agent.ui.glance")}>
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
            { label: t("agent.flow.steps"), value: String(agent.config.call_flow.length) },
            { label: t("agent.flow.fields"), value: String(agent.config.capture_fields.length) },
          ]}
        />
      </Section>
      {canEdit && (
        <Section
          icon={problems.length || mixed ? <TriangleAlert /> : <CheckCircle2 />}
          title={t("agent.ui.ready")}
          hint={problems.length ? t("agent.beforePublish") : mixed ? undefined : t("agent.ui.readyOk")}
        >
          {problems.length ? (
            <ul className="flex flex-col gap-2">
              {problems.map((p) => (
                <li key={p} className="flex items-start gap-2 rounded-control bg-warn-bg px-3 py-2 text-sm text-warn">
                  <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                  <span>{p}</span>
                </li>
              ))}
            </ul>
          ) : mixed ? null : (
            <p className="flex items-center gap-2 rounded-control bg-ok-bg px-3 py-2 text-sm text-ok">
              <CheckCircle2 className="size-4 shrink-0" aria-hidden />
              {t("agent.ui.readyLine")}
            </p>
          )}
          <GreetingWarning className="mt-2" greeting={agent.config.greeting} language={agent.config.languages[0]} />
          <HoursWarning className="mt-2" agent={agent} />
          {!agent.config.recording_disclosure_line && (
            <p className="mt-2 flex items-start gap-2 rounded-control bg-warn-bg px-3 py-2 text-sm text-warn">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
              {t("agent.ui.noRecording")}
            </p>
          )}
        </Section>
      )}
      <Section icon={<FileText />} title={t("agent.ui.prompt")} hint={t("agent.ui.promptHint")}>
        <div>
          <Button variant="secondary" size="sm" onClick={() => setShow(!show)} aria-expanded={show}>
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
      </Section>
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
  /** Opens the AI assistant, with a request already typed when given. */
  onAssistant: (request?: string) => void;
}) {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const canDelete = org ? atLeast(org.role, "admin") : false;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((k) => k === params.get("tab")) ?? "overview";
  // Every tab of the agent page uses the full window width.
  useWidePage(true);
  const [name, setName] = useState(agent.name);
  const [config, setConfig] = useState<AgentConfig>(agent.config);
  const [publishing, setPublishing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const dirty = name !== agent.name || JSON.stringify(config) !== JSON.stringify(agent.config);
  useEffect(() => onDirty(dirty), [dirty, onDirty]);

  const save = useMutation({
    mutationFn: () => updateAgent(agent.id, { name: name.trim(), config: withoutBlankLines(config), expected_revision: agent.draft_revision }),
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
  const lang = useLanguageName();

  const tourSteps = useMemo<TourStep[]>(() => {
    const tab = (k: TabKey) => () => setParams({ tab: k }, { replace: true });
    const s = (key: string, target: string, onEnter?: () => void): TourStep => ({
      target,
      onEnter,
      title: t(`tour.agent.${key}.title`, { name: agent.name }),
      body: t(`tour.agent.${key}.body`, { name: agent.name }),
    });
    return [
      s("flow", "tab-panel", tab("flow")),
      ...(canEdit ? [s("assistant", "agent-assistant")] : []),
      s("persona", "tab-panel", tab("persona")),
      s("voice", "tab-panel", tab("voice")),
      s("rules", "tab-panel", tab("rules")),
      s("knowledge", "tab-panel", tab("knowledge")),
      ...(canEdit
        ? [
            s("publish", "agent-publish", tab("flow")),
            {
              ...s("test", "agent-test"),
              finish: { label: t("tour.agent.test.cta"), run: () => navigate(`/agents/${agent.id}/test`) },
            },
          ]
        : []),
    ];
  }, [t, agent.name, agent.id, canEdit, setParams, navigate]);
  useEffect(() => {
    document.title = `${agent.name} · Vakta`;
  }, [agent.name]);
  usePageTour("agent", tourSteps, params.get("created") === "1");

  return (
    <>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <span className="relative grid size-14 shrink-0 place-items-center rounded-2xl border border-accent/15 bg-accent-soft text-xl font-semibold text-accent">
            {agent.name.slice(0, 1).toUpperCase()}
            <span
              aria-hidden
              className={cn(
                "absolute -right-0.5 -bottom-0.5 size-3.5 rounded-full border-2 border-surface",
                agent.current_version ? "bg-ok" : "bg-hot-dot",
              )}
            />
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate text-[26px] leading-tight font-semibold tracking-tight">{agent.name}</h1>
              {agent.current_version ? (
                <StatusPill tone="ok">{t("agent.live", { n: agent.current_version.version_no })}</StatusPill>
              ) : (
                <StatusPill tone="neutral">{t("agents.draft")}</StatusPill>
              )}
              {agent.current_version && agent.has_unpublished_changes && <StatusPill tone="warn">{t("agents.unpublished")}</StatusPill>}
            </div>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 text-sm text-muted">
              {[agent.description, agent.languages.map((l) => lang(l)).join(", ")]
                .filter(Boolean)
                .map((part, i) => (
                  <span key={i} className="flex max-w-full min-w-0 items-center gap-2">
                    {i > 0 && <span aria-hidden>·</span>}
                    <span className="max-w-md truncate">{part}</span>
                  </span>
                ))}
            </p>
          </div>
        </div>
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" data-tour="agent-assistant" icon={<Sparkles className="size-4" aria-hidden />} onClick={() => onAssistant()}>
              {t("builder.assistant.open")}
            </Button>
            <RingMeButton agentId={agent.id} />
            <ButtonLink
              to={`/agents/${agent.id}/test`}
              variant="secondary"
              data-tour="agent-test"
              icon={<FlaskConical className="size-4" aria-hidden />}
            >
              {t("agent.testConsole")}
            </ButtonLink>
            <Button
              data-tour="agent-publish"
              disabled={dirty || !agent.has_unpublished_changes}
              title={dirty ? t("agent.saveFirst") : undefined}
              icon={<Upload className="size-4" aria-hidden />}
              onClick={() => setPublishing(true)}
            >
              {t("agent.publish")}
            </Button>
          </div>
        )}
      </header>
      {params.get("created") && <Notice tone="ok" className="mb-4" lines={[t("agent.created")]} />}
      <PublishDialog agent={agent} open={publishing} onClose={() => setPublishing(false)} />
      <Tabs
        label={t("agent.settings")}
        tabs={TABS.map((k) => ({ value: k, label: t(`agent.tabs.${k}`), icon: TAB_ICONS[k] }))}
        value={tab}
        onChange={(k) => setParams({ tab: k }, { replace: true })}
      >
        {tab === "voice" ? (
          // The voice tab brings its own panels (no card around it).
          <VoiceSection {...props} onRewrite={canEdit ? onAssistant : undefined} dirty={dirty} />
        ) : tab === "overview" ? (
          <>
            <TabIntro icon={<Target />} title={t("agent.ui.overview")} text={t("agent.ui.overviewIntro")} />
            <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
              <div className="flex flex-col gap-5">
                <BasicsSection {...props} name={name} setName={setName} />
              </div>
              <OverviewFacts agent={agent} canEdit={canEdit} />
            </div>
          </>
        ) : tab === "flow" ? (
          <FlowSection {...props} />
        ) : tab === "persona" ? (
          <PersonaSection {...props} />
        ) : tab === "rules" ? (
          <RulesSection {...props} />
        ) : tab === "compliance" ? (
          <ComplianceSection {...props} />
        ) : tab === "knowledge" ? (
          <>
            <TabIntro icon={<BookOpen />} title={t("agent.ui.knowledge")} text={t("agent.ui.knowledgeIntro")} />
            <KnowledgePanel agentId={agent.id} canEdit={canEdit} />
          </>
        ) : tab === "instant" ? (
          <InstantPanel agentId={agent.id} canEdit={canEdit} />
        ) : tab === "incoming" ? (
          <InboundPanel agentId={agent.id} canEdit={canEdit} />
        ) : (
          <>
            <TabIntro icon={<History />} title={t("agent.versions")} text={t("agent.ui.versionsIntro")} />
            <Card>
              <Versions agent={agent} canEdit={canEdit} />
            </Card>
          </>
        )}
      </Tabs>
      {save.isError && (
        <Notice tone="bad" className="mt-4" title={t("agent.notSaved")} lines={conflict ? [t("agent.conflict")] : errorLines(save.error)} />
      )}
      {canEdit && EDIT_TABS.includes(tab) && (
        // The room on the right is for the two round buttons that float there (setup guide, assistant).
        <div className="sticky bottom-3 z-10 mt-4 flex items-center gap-3 rounded-card max-sm:gap-2 sm:flex-wrap border border-line bg-surface/95 py-3 pr-[152px] pl-4 shadow-lg backdrop-blur">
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
              <Undo2 className="size-4 sm:hidden" aria-hidden />
              <span className="max-sm:sr-only">{t("agent.discard")}</span>
            </Button>
          )}
          <span className={"text-sm text-muted max-sm:sr-only"} aria-live="polite">
            {dirty ? t("agent.unsaved") : t("agent.allSaved")}
          </span>
          {canDelete && !dirty && (
            <Button variant="ghost" className="ml-auto text-bad" onClick={() => setConfirmDelete(true)}>
              <Trash2 className="size-4 sm:hidden" aria-hidden />
              <span className="max-sm:sr-only">{t("agent.delete")}</span>
            </Button>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        onConfirm={() => remove.mutate()}
        busy={remove.isPending}
        error={remove.error}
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
  const [request, setRequest] = useState("");
  if (agent.isPending || catalog.isPending) return <LoadingBlock rows={6} />;
  if (agent.isError || catalog.isError) return <ErrorState page error={agent.error ?? catalog.error} onRetry={() => void (agent.isError ? agent : catalog).refetch()} />;
  // key: reset local edits when the server copy changes revision (save, restore, reload)
  return (
    <>
      <Editor
        key={`${agent.data.id}:${agent.data.draft_revision}`}
        agent={agent.data}
        catalog={catalog.data}
        onDirty={setDirty}
        onAssistant={(text) => {
          setRequest(text ?? "");
          setAssistant(true);
        }}
      />
      <AssistantPanel agent={agent.data} dirty={dirty} request={request} open={assistant} onClose={() => setAssistant(false)} />
    </>
  );
}
