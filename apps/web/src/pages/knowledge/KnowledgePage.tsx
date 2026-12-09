import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";

import { listAgents } from "../../api/agents";
import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { KnowledgePanel } from "./KnowledgePanel";

/** Knowledge belongs to an agent: pick one, then manage its documents. */
export function KnowledgePage() {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const [params, setParams] = useSearchParams();
  const items = agents.data?.items ?? [];
  const selected = items.find((a) => a.id === params.get("agent")) ?? items[0];

  return (
    <section aria-labelledby="kb-title" className="flex flex-col gap-6">
      <PageHeader
        id="kb-title"
        title="Knowledge base"
        description="Documents and FAQs an agent answers from. Knowledge belongs to one agent."
        actions={
          selected && (
            <div className="w-56">
              <SelectField label="Agent" value={selected.id} onChange={(e) => setParams({ agent: e.target.value })}>
                {items.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </SelectField>
            </div>
          )
        }
      />
      {agents.isPending ? (
        <Skeleton className="h-40" />
      ) : agents.isError ? (
        <ErrorAlert lines={errorLines(agents.error)} />
      ) : !selected ? (
        <Panel>
          <EmptyState
            icon="book"
            title="No agent yet"
            action={
              <LinkButton to="/agents/new" variant="primary">
                Create an agent
              </LinkButton>
            }
          >
            Knowledge is attached to an agent. Create an agent first.
          </EmptyState>
        </Panel>
      ) : (
        <KnowledgePanel key={selected.id} agentId={selected.id} canEdit={canEdit} />
      )}
    </section>
  );
}
