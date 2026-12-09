import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { LANGUAGE_LABELS, listAgents } from "../../api/agents";
import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";
import { dateTime } from "../../lib/format";

export function AgentListPage() {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });

  return (
    <section aria-labelledby="agents-title" className="flex flex-col gap-6">
      <PageHeader
        id="agents-title"
        title="AI agents"
        description="Each agent is a voice that calls your contacts: its persona, languages, rules and knowledge."
        actions={
          canEdit && (
            <LinkButton to="/agents/new" variant="primary">
              <Icon name="plus" />
              New agent
            </LinkButton>
          )
        }
      />
      <Panel flush>
        {agents.isPending ? (
          <div className="flex flex-col gap-2 p-5">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : agents.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(agents.error)} />
          </div>
        ) : agents.data.items.length === 0 ? (
          <EmptyState
            icon="bot"
            title="No agents yet"
            action={
              canEdit && (
                <LinkButton to="/agents/new" variant="primary">
                  Create your first agent
                </LinkButton>
              )
            }
          >
            An agent is the voice that calls your contacts: its persona, language, rules and knowledge.
          </EmptyState>
        ) : (
          <div className={table.wrap}>
            <table className={table.table}>
              <thead className={table.thead}>
                <tr>
                  <th className={table.th}>Agent</th>
                  <th className={`${table.th} hidden sm:table-cell`}>Languages</th>
                  <th className={table.th}>Status</th>
                  <th className={`${table.th} hidden md:table-cell`}>Updated</th>
                </tr>
              </thead>
              <tbody>
                {agents.data.items.map((a) => (
                  <tr key={a.id} className={table.tr}>
                    <td className={table.td}>
                      <div className="flex items-center gap-3">
                        <span
                          aria-hidden
                          className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent/10 font-semibold text-accent"
                        >
                          {a.name.charAt(0).toUpperCase()}
                        </span>
                        <div className="min-w-0">
                          <Link to={`/agents/${a.id}`} className="font-medium hover:underline">
                            {a.name}
                          </Link>
                          {a.description && <p className="mt-0.5 line-clamp-1 text-xs text-muted">{a.description}</p>}
                        </div>
                      </div>
                    </td>
                    <td className={`${table.td} hidden text-muted sm:table-cell`}>
                      {a.languages.map((l) => LANGUAGE_LABELS[l]).join(", ")}
                    </td>
                    <td className={table.td}>
                      {a.status === "published" ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone="ok">v{a.current_version_no}</Badge>
                          {a.has_unpublished_changes && <Badge tone="warn">Unpublished edits</Badge>}
                        </div>
                      ) : (
                        <Badge tone="neutral">Draft</Badge>
                      )}
                    </td>
                    <td className={`${table.td} hidden whitespace-nowrap text-muted md:table-cell`}>
                      {dateTime(a.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </section>
  );
}
