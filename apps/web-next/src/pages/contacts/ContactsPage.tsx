import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Upload } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { createContact, listContacts, listTags, type ContactFilters, type ContactSummary, type Purpose } from "../../api/contacts";
import { useAuth } from "../../auth/AuthProvider";
import {
  Button,
  ButtonLink,
  Card,
  ChipInput,
  DataTable,
  Dialog,
  Field,
  FilterBar,
  FilterSelect,
  Input,
  Notice,
  PageHeader,
  SavedViews,
  SearchBox,
  type Column,
} from "../../components/kit";
import { collectRows } from "../../lib/exportRows";
import { contactStatusPill } from "./contactLabels";

export const PURPOSES: Purpose[] = ["promotional", "service", "transactional"];

function AddContactDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [tags, setTags] = useState<string[]>([]);
  const create = useMutation({
    mutationFn: () => createContact({ phone, name, tags }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      onClose();
      void navigate(`/contacts/${c.id}`);
    },
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("contacts.add")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button disabled={create.isPending || !phone.trim()} onClick={() => create.mutate()}>
            {create.isPending ? t("common.saving") : t("contacts.add")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{t("contacts.addHelp")}</p>
        <Field label={t("contacts.phone")} hint={t("contacts.phoneHint")}>
          {(p) => <Input {...p} value={phone} inputMode="tel" placeholder="98765 43210" required onChange={(e) => setPhone(e.target.value)} />}
        </Field>
        <Field label={t("contacts.name")}>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <ChipInput label={t("contacts.tags")} items={tags} onChange={setTags} max={20} />
        <Notice tone="bad" lines={create.isError ? errorLines(create.error) : []} />
      </div>
    </Dialog>
  );
}

export function ContactsPage() {
  const { t } = useTranslation();
  const { org } = useAuth();
  const canEdit = org ? atLeast(org.role, "manager") : false;
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  const [params, setParams] = useSearchParams();
  const filters: ContactFilters = {
    q: params.get("q") ?? "",
    tag: params.get("tag") ?? "",
    consent: (params.get("consent") ?? "") as Purpose | "",
    status: (params.get("status") ?? "") as ContactFilters["status"],
  };
  const set = (key: string, value: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  const tags = useQuery({ queryKey: ["contact-tags"], queryFn: listTags });
  const contacts = useInfiniteQuery({
    queryKey: ["contacts", filters],
    queryFn: ({ pageParam }) => listContacts({ ...filters, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const rows = contacts.data?.pages.flatMap((p) => p.items);

  const columns: Column<ContactSummary>[] = [
    {
      key: "contact",
      header: t("contacts.contact"),
      optional: false,
      cell: (c) => (
        <>
          <Link to={`/contacts/${c.id}`} className="font-medium hover:underline">
            {c.name || c.phone_e164}
          </Link>
          {c.name && <p className="text-xs text-muted tabular-nums lg:hidden">{c.phone_e164}</p>}
        </>
      ),
      csv: (c) => c.name,
    },
    { key: "phone", header: t("contacts.phone"), hideBelow: "lg", cell: (c) => <span className="tabular-nums">{c.phone_e164}</span>, csv: (c) => c.phone_e164 },
    {
      key: "tags",
      header: t("contacts.tags"),
      hideBelow: "sm",
      cell: (c) => (
        <span className="flex flex-wrap gap-1">
          {c.tags.map((tag) => (
            <span key={tag} className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-muted">
              {tag}
            </span>
          ))}
        </span>
      ),
      csv: (c) => c.tags.join(" "),
    },
    {
      key: "consent",
      header: t("contacts.consent"),
      cell: (c) =>
        c.consent_purposes.length === 0 ? (
          <span className="text-xs text-muted">{t("contacts.none")}</span>
        ) : (
          <span className="text-xs">{c.consent_purposes.map((p) => t(`contacts.purpose.${p}`)).join(", ")}</span>
        ),
      csv: (c) => c.consent_purposes.join(" "),
    },
    { key: "status", header: t("contacts.status"), cell: (c) => contactStatusPill(c, t), csv: (c) => (c.suppressed ? "suppressed" : c.status) },
  ];

  return (
    <>
      <PageHeader
        title={t("contacts.title")}
        subtitle={t("contacts.subtitle")}
        actions={
          canEdit && (
            <>
              <ButtonLink to="/contacts/import" variant="secondary" icon={<Upload className="size-4" aria-hidden />}>
                {t("contacts.import")}
              </ButtonLink>
              <Button icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
                {t("contacts.add")}
              </Button>
            </>
          )
        }
      />
      <AddContactDialog key={String(adding)} open={adding} onClose={() => setAdding(false)} />
      <Card bodyClassName="p-0" title={t("contacts.list")} action={<SavedViews id="contacts" />}>
        <div className="border-b border-line p-4">
          <FilterBar label={t("filters.label")}>
            <SearchBox label={t("common.search")} placeholder={t("contacts.searchHint")} value={filters.q ?? ""} onSearch={(v) => set("q", v)} />
            <FilterSelect
              label={t("contacts.tag")}
              value={filters.tag ?? ""}
              onChange={(v) => set("tag", v)}
              options={(tags.data ?? []).map((x) => ({ value: x.tag, label: `${x.tag} (${x.count})` }))}
            />
            <FilterSelect
              label={t("contacts.consent")}
              value={filters.consent ?? ""}
              onChange={(v) => set("consent", v)}
              options={PURPOSES.map((p) => ({ value: p, label: t("contacts.validConsent", { purpose: t(`contacts.purpose.${p}`) }) }))}
            />
            <FilterSelect
              label={t("contacts.status")}
              value={filters.status ?? ""}
              onChange={(v) => set("status", v)}
              options={[
                { value: "active", label: t("contacts.statuses.active") },
                { value: "do_not_call", label: t("contacts.statuses.do_not_call") },
              ]}
            />
          </FilterBar>
        </div>
        <DataTable
          id="contacts"
          caption={t("contacts.list")}
          columns={columns}
          rows={rows}
          rowKey={(c) => c.id}
          onRowClick={(c) => navigate(`/contacts/${c.id}`)}
          exportName={canEdit ? "contacts" : undefined}
          exportAll={() =>
            collectRows<ContactSummary, string>(async (cursor) => {
              const p = await listContacts({ ...filters, cursor, limit: 200 });
              return { items: p.items, next: p.next_cursor };
            })
          }
          loading={contacts.isPending}
          error={contacts.isError ? contacts.error : undefined}
          onRetry={() => void contacts.refetch()}
          empty={{ title: t("contacts.emptyTitle"), body: t("contacts.emptyBody") }}
        />
        {contacts.hasNextPage && (
          <div className="flex justify-center border-t border-line p-3">
            <Button variant="secondary" onClick={() => void contacts.fetchNextPage()} disabled={contacts.isFetchingNextPage}>
              {contacts.isFetchingNextPage ? t("common.loading") : t("common.loadMore")}
            </Button>
          </div>
        )}
        {contacts.isFetching && !contacts.isPending && <span className="sr-only">{t("common.loading")}</span>}
      </Card>
    </>
  );
}
