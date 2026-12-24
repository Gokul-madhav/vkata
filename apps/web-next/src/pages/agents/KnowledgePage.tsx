import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { listAgents } from "../../api/agents";
import { atLeast } from "../../api/auth";
import { useAuth } from "../../auth/AuthProvider";
import { ButtonLink, Card, EmptyState, ErrorState, FilterSelect, LoadingBlock, PageHeader } from "../../components/kit";
import { KnowledgePanel } from "./KnowledgePanel";

/** Knowledge belongs to an agent: pick one, then manage its documents. */
export function KnowledgePage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const [params, setParams] = useSearchParams();
  const items = agents.data?.items ?? [];
  const selected = items.find((a) => a.id === params.get("agent")) ?? items[0];
  return (
    <>
      <PageHeader
        title={t("knowledge.title")}
        subtitle={t("knowledge.subtitle")}
        actions={
          selected && (
            <FilterSelect
              label={t("filters.agent")}
              value={selected.id}
              onChange={(v) => v && setParams({ agent: v })}
              options={items.map((a) => ({ value: a.id, label: a.name }))}
            />
          )
        }
      />
      {agents.isPending ? (
        <LoadingBlock rows={4} />
      ) : agents.isError ? (
        <ErrorState error={agents.error} onRetry={() => void agents.refetch()} />
      ) : !selected ? (
        <Card>
          <EmptyState
            title={t("knowledge.noAgent")}
            body={t("knowledge.noAgentBody")}
            action={canEdit && <ButtonLink to="/agents/new">{t("agents.new")}</ButtonLink>}
          />
        </Card>
      ) : (
        <KnowledgePanel key={selected.id} agentId={selected.id} canEdit={canEdit} />
      )}
    </>
  );
}
