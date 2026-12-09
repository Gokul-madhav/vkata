import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { createAgent, getCatalog, LANGUAGE_LABELS, type AgentConfig, type Catalog } from "../../api/agents";
import { errorLines } from "../../api/client";
import { ErrorAlert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Card, Skeleton } from "../../components/ui/Card";
import { PageHeader } from "../../components/ui/Page";
import {
  BasicsSection,
  ComplianceSection,
  PersonaSection,
  RulesSection,
  VoiceSection,
} from "./sections";
import { newAgentConfig, withVoices } from "./draft";

const STEPS = ["Basics", "Persona", "Language & voice", "Conversation rules", "Disclosures", "Review"] as const;

function Wizard({ catalog }: { catalog: Catalog }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [config, setConfig] = useState<AgentConfig>(() => newAgentConfig(catalog));
  const set = (patch: Partial<AgentConfig>) => setConfig((c) => withVoices({ ...c, ...patch }, catalog));
  const create = useMutation({
    mutationFn: () => createAgent(name.trim(), config),
    onSuccess: async (agent) => {
      await queryClient.invalidateQueries({ queryKey: ["agents"] });
      navigate(`/agents/${agent.id}?tab=knowledge&created=1`);
    },
  });
  const props = { config, set, catalog };
  const canNext = step !== 0 || name.trim().length > 0;

  return (
    <div className="flex flex-col gap-5">
      <ol className="flex flex-wrap gap-2 text-xs" aria-label="Steps">
        {STEPS.map((label, i) => (
          <li key={label}>
            <button
              type="button"
              disabled={i > step && !canNext}
              onClick={() => setStep(i)}
              aria-current={i === step ? "step" : undefined}
              className={`rounded-full px-3 py-1 font-medium ${
                i === step ? "bg-accent text-accent-ink" : i < step ? "bg-surface-2 text-ink" : "bg-surface-2 text-muted"
              }`}
            >
              {i + 1}. {label}
            </button>
          </li>
        ))}
      </ol>
      <Card>
        <h2 className="mb-4 text-lg font-semibold">{STEPS[step]}</h2>
        {step === 0 && <BasicsSection {...props} name={name} setName={setName} />}
        {step === 1 && <PersonaSection {...props} />}
        {step === 2 && <VoiceSection {...props} />}
        {step === 3 && <RulesSection {...props} />}
        {step === 4 && <ComplianceSection {...props} />}
        {step === 5 && (
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">
            <dt className="text-muted">Name</dt>
            <dd>{name || "—"}</dd>
            <dt className="text-muted">Objective</dt>
            <dd>{config.primary_objective || "—"}</dd>
            <dt className="text-muted">Languages</dt>
            <dd>{config.languages.map((l) => LANGUAGE_LABELS[l]).join(", ")}</dd>
            <dt className="text-muted">Greeting</dt>
            <dd>{config.greeting || "—"}</dd>
            <dt className="text-muted">Rules</dt>
            <dd>{config.conversation_rules.length} rules, {config.objection_handling.length} objections</dd>
            <dt className="text-muted">Next</dt>
            <dd>The agent is saved as a draft. Then add knowledge, try it in the test console and publish.</dd>
          </dl>
        )}
      </Card>
      {create.isError && <ErrorAlert lines={errorLines(create.error)} title="The agent couldn't be created" />}
      <div className="flex justify-between gap-3">
        {step > 0 ? <Button onClick={() => setStep(step - 1)}>Back</Button> : <Link to="/agents" className="px-2 py-2 text-sm text-muted">Cancel</Link>}
        {step < STEPS.length - 1 ? (
          <Button variant="primary" disabled={!canNext} onClick={() => setStep(step + 1)}>
            Next
          </Button>
        ) : (
          <Button variant="primary" disabled={!name.trim() || create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? "Creating…" : "Create agent"}
          </Button>
        )}
      </div>
    </div>
  );
}

export function AgentWizardPage() {
  const catalog = useQuery({ queryKey: ["agent-catalog"], queryFn: getCatalog, staleTime: Infinity });
  return (
    <section aria-labelledby="wizard-title" className="flex max-w-3xl flex-col gap-6">
      <PageHeader
        id="wizard-title"
        back={{ to: "/agents", label: "AI agents" }}
        title="New agent"
        description="Give the agent a name, a goal and its languages. You can change everything later before publishing."
      />
      {catalog.isPending ? (
        <Skeleton className="h-64" />
      ) : catalog.isError ? (
        <ErrorAlert lines={errorLines(catalog.error)} />
      ) : (
        <Wizard catalog={catalog.data} />
      )}
    </section>
  );
}
