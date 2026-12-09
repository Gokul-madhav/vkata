import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { listAgents } from "../../api/agents";
import { atLeast } from "../../api/auth";
import {
  addTestNumber,
  formatDateTime,
  formatDuration,
  formatInr,
  humanize,
  LIVE_STATUSES,
  listCalls,
  listTestNumbers,
  placeTestCall,
  removeTestNumber,
  statusTone,
} from "../../api/calls";
import { errorLines } from "../../api/client";
import { listNumbers } from "../../api/compliance";
import { useAuth } from "../../auth/AuthProvider";
import { CallFilterBar } from "../../components/CallFilterBar";
import { useCallFilters } from "../../lib/callFilters";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button, LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";
import {
  controlClass,
  SelectField,
  TextField,
} from "../../components/ui/Field";

function TestNumbersCard({ onUse }: { onUse: (e164: string) => void }) {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["test-numbers"],
    queryFn: listTestNumbers,
  });
  const [number, setNumber] = useState("");
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [consent, setConsent] = useState(false);

  const add = useMutation({
    mutationFn: () =>
      addTestNumber({
        number: number.trim(),
        label: label.trim(),
        consent_note: note.trim(),
        consent_confirmed: consent,
      }),
    onSuccess: (n) => {
      setNumber("");
      setLabel("");
      setNote("");
      setConsent(false);
      void qc.invalidateQueries({ queryKey: ["test-numbers"] });
      onUse(n.e164);
    },
  });
  const remove = useMutation({
    mutationFn: removeTestNumber,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["test-numbers"] }),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    add.mutate();
  }

  const count = (list.data ?? []).length;
  return (
    <details className="group border-t border-line">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3 text-sm font-medium text-muted select-none hover:text-ink">
        <Icon name="chevron" className="size-3.5 transition group-open:rotate-90" />
        Test numbers{count > 0 ? ` (${count})` : ""}
        <span className="font-normal">· who may receive test calls</span>
      </summary>
      <div className="flex flex-col gap-4 px-5 pb-5">
        <p className="text-sm text-muted">
          Any phone you add here can receive test calls. Add a number only if the person has agreed to get a test
          call from an AI agent. Numbers on your do-not-call list are never called.
        </p>

        {list.isError ? (
          <ErrorAlert lines={errorLines(list.error)} />
        ) : count > 0 ? (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {(list.data ?? []).map((n) => (
              <li key={n.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-sm">
                <div className="min-w-0">
                  <span className="font-medium tabular-nums">{n.e164}</span>
                  {n.label && <span className="ml-2 text-muted">{n.label}</span>}
                  {n.consent_note && <p className="text-xs text-muted">{n.consent_note}</p>}
                </div>
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => onUse(n.e164)}>
                    Use
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => remove.mutate(n.id)}
                    disabled={remove.isPending}
                    aria-label={`Remove ${n.e164}`}
                  >
                    Remove
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          !list.isPending && <p className="text-sm text-muted">No test numbers yet.</p>
        )}

        <form onSubmit={submit} className="grid gap-4 rounded-lg bg-surface-2/50 p-4 md:grid-cols-3">
          <TextField
            label="Phone number"
            placeholder="98765 43210 or +919876543210"
            value={number}
            onChange={(e) => setNumber(e.target.value)}
            inputMode="tel"
            required
          />
          <TextField
            label="Name (optional)"
            placeholder="Ravi"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            maxLength={80}
          />
          <TextField
            label="How they agreed (optional)"
            placeholder="Asked on WhatsApp, 2 Dec"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={300}
          />
          <div className="flex flex-col gap-3 md:col-span-3">
            <ErrorAlert lines={add.isError ? errorLines(add.error) : []} title="The number was not added" />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                  className="mt-0.5"
                />
                <span>This person agreed to receive test calls from an AI agent on this number.</span>
              </label>
              <Button type="submit" disabled={add.isPending || !number.trim() || !consent}>
                {add.isPending ? "Adding…" : "Add test number"}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </details>
  );
}

function TestCallCard({
  to,
  setTo,
}: {
  to: string;
  setTo: (v: string) => void;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const agents = useQuery({ queryKey: ["agents"], queryFn: listAgents });
  const numbers = useQuery({
    queryKey: ["phone-numbers"],
    queryFn: listNumbers,
  });
  const testNumbers = useQuery({
    queryKey: ["test-numbers"],
    queryFn: listTestNumbers,
  });
  const [agentId, setAgentId] = useState("");
  const [numberId, setNumberId] = useState("");

  const published = (agents.data?.items ?? []).filter(
    (a) => a.current_version_no != null,
  );
  const active = (numbers.data ?? []).filter((n) => n.status === "active");

  const call = useMutation({
    mutationFn: () =>
      placeTestCall({
        agent_id: agentId || published[0]?.id || "",
        to: to.trim(),
        phone_number_id: numberId || null,
      }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["calls"] });
      navigate(`/calls/${c.id}`);
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    call.mutate();
  }

  return (
    <>
      {published.length === 0 && !agents.isPending ? (
        <div className="px-5 py-4">
          <EmptyState
            compact
            icon="bot"
            title="You need a published agent first."
            action={<LinkButton to="/agents">Go to AI agents</LinkButton>}
          />
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3 p-5">
          <div className="grid items-start gap-4 md:grid-cols-[1fr_1fr_1fr_auto]">
            <SelectField label="Agent" value={agentId} onChange={(e) => setAgentId(e.target.value)}>
              {published.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} (v{a.current_version_no})
                </option>
              ))}
            </SelectField>
            <SelectField
              label="Call from"
              value={numberId}
              onChange={(e) => setNumberId(e.target.value)}
              hint={active.length === 0 ? "Add a number in Settings → Compliance." : undefined}
            >
              <option value="">Pick automatically</option>
              {active.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.e164} {n.label ? `· ${n.label}` : ""}
                </option>
              ))}
            </SelectField>
            <TextField
              label="Call to"
              placeholder="+91XXXXXXXXXX"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              required
              inputMode="tel"
              list="test-number-options"
              hint="Pick one of your test numbers, or type one."
            />
            <datalist id="test-number-options">
              {(testNumbers.data ?? []).map((n) => (
                <option key={n.id} value={n.e164}>
                  {n.label}
                </option>
              ))}
            </datalist>
            <Button type="submit" variant="primary" className="md:mt-[22px]" disabled={call.isPending || !to.trim()}>
              <Icon name="phone" />
              {call.isPending ? "Placing call…" : "Call now"}
            </Button>
          </div>
          <ErrorAlert lines={call.isError ? errorLines(call.error) : []} title="The call was not placed" />
        </form>
      )}
    </>
  );
}

const SORTS = [
  { value: "-queued_at", label: "Newest first" },
  { value: "queued_at", label: "Oldest first" },
  { value: "-duration", label: "Longest first" },
  { value: "duration", label: "Shortest first" },
];
const PAGE_SIZE = 25;

export function CallsPage() {
  const navigate = useNavigate();
  const { org } = useAuth();
  const canCall = org ? atLeast(org.role, "manager") : false;
  const [to, setTo] = useState("");
  const [filters] = useCallFilters();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const sort = params.get("sort") ?? "-queued_at";
  const page = Math.max(1, Number(params.get("page") ?? "1") || 1);
  const setParam = (key: string, value: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        if (key !== "page") next.delete("page");
        return next;
      },
      { replace: true },
    );
  const [search, setSearch] = useState(q);
  const calls = useQuery({
    queryKey: ["calls", filters, q, sort, page],
    queryFn: () =>
      listCalls({ ...filters, q, sort, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.items.some((c) => LIVE_STATUSES.includes(c.status))
        ? 3000
        : false,
  });
  const pages = calls.data
    ? Math.max(1, Math.ceil(calls.data.total / PAGE_SIZE))
    : 1;

  return (
    <section aria-labelledby="calls-title" className="flex flex-col gap-6">
      <PageHeader
        id="calls-title"
        title="Calls"
        description="Every call from campaigns and test calls. Filter, search and sort on the server."
      />

      {canCall && (
        <Panel
          flush
          icon="flask"
          title="Place a test call"
          description={
            <>
              Calls one phone through the same compliance gate and state machine as a campaign: one of your test
              numbers or a number in <code>DIAL_ALLOWLIST</code>, inside the calling window from <code>.env</code>.
            </>
          }
        >
          <TestCallCard to={to} setTo={setTo} />
          <TestNumbersCard onUse={setTo} />
        </Panel>
      )}

      <Panel flush title="Call history" icon="phone">
        <div className="flex flex-col gap-4 border-b border-line p-4">
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              setParam("q", search.trim());
            }}
          >
            <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs font-medium text-muted sm:max-w-sm">
              Search
              <span className="relative">
                <Icon name="search" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
                <input
                  type="search"
                  className={`${controlClass} pl-9 text-ink`}
                  placeholder="Contact name or last digits"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </span>
            </label>
            <Button type="submit">Search</Button>
            <label className="ml-auto flex flex-col gap-1 text-xs font-medium text-muted">
              Sort
              <select className={`${controlClass} text-ink`} value={sort} onChange={(e) => setParam("sort", e.target.value)}>
                {SORTS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
          </form>
          <CallFilterBar />
        </div>

        {calls.isPending ? (
          <div className="flex flex-col gap-2 p-5">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : calls.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(calls.error)} />
          </div>
        ) : calls.data.items.length === 0 ? (
          <EmptyState icon="phone" title="No calls match">
            Change the filters, place a test call above, or start a campaign.
          </EmptyState>
        ) : (
          <div className={table.wrap}>
            <table className={table.table}>
              <thead className={table.thead}>
                <tr>
                  <th className={table.th}>To</th>
                  <th className={table.th}>Status</th>
                  <th className={`${table.th} hidden lg:table-cell`}>Outcome (AI)</th>
                  <th className={`${table.th} hidden lg:table-cell`}>Intent</th>
                  <th className={`${table.th} hidden md:table-cell`}>Campaign · agent</th>
                  <th className={`${table.th} text-right`}>Duration</th>
                  <th className={`${table.th} text-right`}>Cost</th>
                  <th className={`${table.th} hidden sm:table-cell`}>Queued</th>
                </tr>
              </thead>
              <tbody>
                {calls.data.items.map((c) => (
                  <tr
                    key={c.id}
                    className={`${table.tr} cursor-pointer`}
                    // The whole row opens the call; links inside it (number, campaign) still work.
                    onClick={(e) => {
                      if (!(e.target as HTMLElement).closest("a, button")) navigate(`/calls/${c.id}`);
                    }}
                  >
                    <td className={`${table.td} whitespace-nowrap`}>
                      <Link to={`/calls/${c.id}`} className="font-medium tabular-nums hover:underline">
                        {c.to_masked}
                      </Link>
                      {c.contact_name && <span className="block text-xs text-muted">{c.contact_name}</span>}
                    </td>
                    <td className={`${table.td} whitespace-nowrap`}>
                      <Badge tone={statusTone(c.status)}>{humanize(c.status)}</Badge>
                    </td>
                    <td className={`${table.td} hidden lg:table-cell`}>
                      {c.analysis_outcome ? humanize(c.analysis_outcome) : <span className="text-muted">—</span>}
                    </td>
                    <td className={`${table.td} hidden lg:table-cell`}>
                      {c.buying_intent ? humanize(c.buying_intent) : <span className="text-muted">—</span>}
                      {c.sentiment && <span className="block text-xs text-muted">{humanize(c.sentiment)}</span>}
                    </td>
                    <td className={`${table.td} hidden max-w-56 md:table-cell`}>
                      {c.campaign_id ? (
                        <Link to={`/campaigns/${c.campaign_id}`} className="line-clamp-1 hover:underline">
                          {c.campaign_name ?? "Campaign"}
                        </Link>
                      ) : (
                        <span className="text-muted">Test call</span>
                      )}
                      {c.agent_name && <span className="block text-xs text-muted">{c.agent_name}</span>}
                    </td>
                    <td className={`${table.td} text-right whitespace-nowrap tabular-nums`}>
                      {formatDuration(c.duration_s)}
                    </td>
                    <td className={`${table.td} text-right whitespace-nowrap tabular-nums`}>{formatInr(c.cost_inr)}</td>
                    <td className={`${table.td} hidden whitespace-nowrap text-muted sm:table-cell`}>
                      {formatDateTime(c.queued_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {calls.data && calls.data.total > 0 && (
          <nav className="flex items-center justify-between border-t border-line px-5 py-3 text-sm" aria-label="Pages">
            <span className="text-muted">
              {calls.data.total} call{calls.data.total === 1 ? "" : "s"} · page {page} of {pages}
            </span>
            <div className="flex gap-2">
              <Button size="sm" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))}>
                Previous
              </Button>
              <Button size="sm" disabled={page >= pages} onClick={() => setParam("page", String(page + 1))}>
                Next
              </Button>
            </div>
          </nav>
        )}
      </Panel>
    </section>
  );
}
