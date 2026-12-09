import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { atLeast } from "../../api/auth";
import { CAMPAIGN_STATUS_LABELS, listCampaigns } from "../../api/campaigns";
import { errorLines } from "../../api/client";
import { PURPOSE_LABELS } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";
import { ProgressBar, StatusBadge } from "./parts";

export function CampaignListPage() {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const campaigns = useQuery({
    queryKey: ["campaigns"],
    queryFn: listCampaigns,
    refetchInterval: (q) =>
      q.state.data?.items.some((c) => ["running", "stopping", "scheduled"].includes(c.status)) ? 5000 : false,
  });

  return (
    <section aria-labelledby="campaigns-title" className="flex flex-col gap-6">
      <PageHeader
        id="campaigns-title"
        title="Campaigns"
        description="Call a group of contacts with a published agent, inside the hours you choose."
        actions={
          canEdit && (
            <LinkButton to="/campaigns/new" variant="primary">
              <Icon name="plus" />
              New campaign
            </LinkButton>
          )
        }
      />
      <Panel flush>
        {campaigns.isPending ? (
          <div className="flex flex-col gap-2 p-5">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : campaigns.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(campaigns.error)} />
          </div>
        ) : campaigns.data.items.length === 0 ? (
          <EmptyState
            icon="megaphone"
            title="No campaigns yet"
            action={
              canEdit && (
                <LinkButton to="/campaigns/new" variant="primary">
                  Create your first campaign
                </LinkButton>
              )
            }
          >
            A campaign calls a group of contacts with one of your published agents, inside the hours you choose.
          </EmptyState>
        ) : (
          <div className={table.wrap}>
            <table className={table.table}>
              <thead className={table.thead}>
                <tr>
                  <th className={table.th}>Campaign</th>
                  <th className={table.th}>Status</th>
                  <th className={`${table.th} hidden w-2/5 md:table-cell`}>Progress</th>
                </tr>
              </thead>
              <tbody>
                {campaigns.data.items.map((c) => (
                  <tr key={c.id} className={table.tr}>
                    <td className={table.td}>
                      <Link to={`/campaigns/${c.id}`} className="font-medium hover:underline">
                        {c.name}
                      </Link>
                      <p className="mt-0.5 text-xs text-muted">
                        {PURPOSE_LABELS[c.call_category]} · {c.agent_name}
                        {c.agent_version_no ? ` v${c.agent_version_no}` : ""}
                      </p>
                    </td>
                    <td className={table.td}>
                      <StatusBadge status={c.status} />
                      <span className="sr-only">{CAMPAIGN_STATUS_LABELS[c.status]}</span>
                    </td>
                    <td className={`${table.td} hidden md:table-cell`}>
                      {c.progress.total > 0 ? (
                        <ProgressBar progress={c.progress} />
                      ) : (
                        <span className="text-muted">—</span>
                      )}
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
