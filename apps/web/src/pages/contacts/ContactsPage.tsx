import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  createContact,
  listContacts,
  listTags,
  PURPOSE_LABELS,
  STATUS_LABELS,
  type ContactFilters,
  type ContactSummary,
  type Purpose,
} from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button, LinkButton } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { Icon } from "../../components/ui/Icon";
import { EmptyState, PageHeader, Panel } from "../../components/ui/Page";
import { table } from "../../components/ui/styles";
import { splitTags } from "./tags";

function AddContactForm({ onDone }: { onDone: () => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [tags, setTags] = useState("");
  const create = useMutation({
    mutationFn: () => createContact({ phone, name, tags: splitTags(tags) }),
    onSuccess: (c) => {
      void queryClient.invalidateQueries({ queryKey: ["contacts"] });
      onDone();
      void navigate(`/contacts/${c.id}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <Panel title="Add a contact" description="Only contacts with valid consent can be called; record consent on the contact's page.">
      <form onSubmit={submit} className="flex flex-col gap-4" aria-label="Add a contact">
        <div className="grid gap-4 sm:grid-cols-3">
          <TextField
            label="Phone number"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="98765 43210"
            required
            hint="Indian mobile or landline"
          />
          <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <TextField
            label="Tags"
            value={tags}
            onChange={(e) => setTags(e.target.value)}
            hint="Separate with commas"
          />
        </div>
        {create.isError && <ErrorAlert lines={errorLines(create.error)} />}
        <div className="flex justify-end gap-2">
          <Button onClick={onDone}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={create.isPending || !phone.trim()}>
            {create.isPending ? "Adding…" : "Add contact"}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ContactRow({ c }: { c: ContactSummary }) {
  return (
    <tr className={table.tr}>
      <td className={table.td}>
        <Link to={`/contacts/${c.id}`} className="font-medium hover:underline">
          {c.name || c.phone_e164}
        </Link>
        {c.name && <p className="text-xs text-muted">{c.phone_e164}</p>}
      </td>
      <td className={`${table.td} hidden sm:table-cell`}>
        <div className="flex flex-wrap gap-1">
          {c.tags.map((t) => (
            <span key={t} className="rounded-md border border-line bg-surface-2 px-1.5 py-0.5 text-xs text-muted">
              {t}
            </span>
          ))}
        </div>
      </td>
      <td className={table.td}>
        {c.consent_purposes.length === 0 ? (
          <span className="text-xs text-muted">None</span>
        ) : (
          <span className="text-xs">{c.consent_purposes.map((p) => PURPOSE_LABELS[p]).join(", ")}</span>
        )}
      </td>
      <td className={table.td}>
        {c.suppressed ? (
          <Badge tone="bad">Suppressed</Badge>
        ) : (
          <Badge tone={c.status === "active" ? "ok" : "warn"}>{STATUS_LABELS[c.status]}</Badge>
        )}
      </td>
    </tr>
  );
}

export function ContactsPage() {
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const [adding, setAdding] = useState(false);
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState<ContactFilters>({});
  const tags = useQuery({ queryKey: ["contact-tags"], queryFn: listTags });
  const contacts = useInfiniteQuery({
    queryKey: ["contacts", filters],
    queryFn: ({ pageParam }) => listContacts({ ...filters, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const rows = contacts.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <section aria-labelledby="contacts-title" className="flex flex-col gap-6">
      <PageHeader
        id="contacts-title"
        title="Contacts"
        description="People you may call, with their consent and opt-outs."
        actions={
          canEdit && (
            <>
              <LinkButton to="/contacts/import">
                <Icon name="upload" />
                Import CSV / Excel
              </LinkButton>
              <Button variant="primary" onClick={() => setAdding(true)} disabled={adding}>
                <Icon name="plus" />
                Add contact
              </Button>
            </>
          )
        }
      />
      {adding && <AddContactForm onDone={() => setAdding(false)} />}

      <Panel flush>
      <form
        className="grid gap-3 border-b border-line p-4 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          setFilters((f) => ({ ...f, q: q.trim() }));
        }}
        aria-label="Filter contacts"
      >
        <TextField label="Search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or number" />
        <SelectField
          label="Tag"
          value={filters.tag ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, tag: e.target.value }))}
        >
          <option value="">All tags</option>
          {tags.data?.map((t) => (
            <option key={t.tag} value={t.tag}>
              {t.tag} ({t.count})
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Consent"
          value={filters.consent ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, consent: e.target.value as Purpose | "" }))}
        >
          <option value="">Any</option>
          {(Object.keys(PURPOSE_LABELS) as Purpose[]).map((p) => (
            <option key={p} value={p}>
              Valid {PURPOSE_LABELS[p].toLowerCase()} consent
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Status"
          value={filters.status ?? ""}
          onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value as ContactFilters["status"] }))}
        >
          <option value="">Any</option>
          <option value="active">Active</option>
          <option value="do_not_call">Do not call</option>
        </SelectField>
      </form>

        {contacts.isPending ? (
          <div className="flex flex-col gap-2 p-5">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : contacts.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(contacts.error)} />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState icon="users" title="No contacts found">
            Add contacts one by one or import a spreadsheet. Only contacts with valid consent can be called.
          </EmptyState>
        ) : (
          <div className={table.wrap}>
            <table className={table.table}>
              <thead className={table.thead}>
                <tr>
                  <th className={table.th}>Contact</th>
                  <th className={`${table.th} hidden sm:table-cell`}>Tags</th>
                  <th className={table.th}>Consent</th>
                  <th className={table.th}>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <ContactRow key={c.id} c={c} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {contacts.hasNextPage && (
          <div className="flex justify-center border-t border-line p-3">
            <Button onClick={() => void contacts.fetchNextPage()} disabled={contacts.isFetchingNextPage}>
              {contacts.isFetchingNextPage ? "Loading…" : "Load more"}
            </Button>
          </div>
        )}
      </Panel>
    </section>
  );
}
