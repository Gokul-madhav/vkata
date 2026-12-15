import { useQuery } from "@tanstack/react-query";

import { listAgents } from "../api/agents";
import { listCalls } from "../api/calls";
import { listCampaigns } from "../api/campaigns";
import { listNumbers } from "../api/compliance";
import { listContacts } from "../api/contacts";

export interface SetupItem {
  key: string;
  done: boolean;
  to: string;
}

/** Six first steps, each ticked from real records. */
export function useSetupItems(enabled: boolean): SetupItem[] | null {
  const opts = { enabled, staleTime: 60_000 };
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents, ...opts });
  const calls = useQuery({ queryKey: ["setup", "calls"], queryFn: () => listCalls({ page_size: 1 }), ...opts });
  const numbers = useQuery({ queryKey: ["phone-numbers"], queryFn: listNumbers, ...opts });
  const contacts = useQuery({ queryKey: ["setup", "contacts"], queryFn: () => listContacts(), ...opts });
  const campaigns = useQuery({ queryKey: ["campaigns", "all"], queryFn: listCampaigns, ...opts });
  if (!agents.data) return null;
  const firstAgent = agents.data.items[0];
  const agentTo = firstAgent ? `/agents/${firstAgent.id}` : "/?build=1";
  return [
    { key: "agent", done: agents.data.items.length > 0, to: "/?build=1" },
    { key: "test", done: (calls.data?.total ?? 0) > 0, to: firstAgent ? `${agentTo}/test` : "/?build=1" },
    { key: "publish", done: agents.data.items.some((a) => a.status === "published"), to: agentTo },
    { key: "number", done: (numbers.data ?? []).some((n) => n.status === "active"), to: "/settings/compliance" },
    { key: "contacts", done: (contacts.data?.items.length ?? 0) > 0, to: "/contacts/import" },
    { key: "campaign", done: (campaigns.data?.items ?? []).some((c) => c.status !== "draft"), to: "/campaigns/new" },
  ];
}
