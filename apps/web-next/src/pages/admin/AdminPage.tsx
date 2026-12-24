/** Vakta admin: the platform operator's screens (PLATFORM_ADMIN_EMAILS). English only: this is
 * an internal tool, never shown to customers. The api answers 404 for everyone else. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Navigate } from "react-router";
import { useTranslation } from "react-i18next";

import {
  addOrgNumber,
  createAdminPlan,
  editOrgNumber,
  getAdminOrg,
  getAdminPacks,
  getAdminProviders,
  getAdminSummary,
  grantCredits,
  listAdminNumbers,
  listAdminOrgs,
  listAdminAddons,
  listAdminPlans,
  grantAddon,
  removeOrgNumber,
  saveAdminAddon,
  saveAdminProviders,
  reviewCompliance,
  saveAdminPacks,
  setCreditsLeft,
  setOrgPlan,
  updateAdminPlan,
  type AdminPack,
  type AdminPlan,
  type AdminProviders,
  type ProviderRole,
  type NumberChange,
  type PlanInput,
} from "../../api/admin";
import { errorLines } from "../../api/client";
import type {
  HeaderStatus,
  KycStatus,
  PhoneNumber,
} from "../../api/compliance";
import { useAuth } from "../../auth/AuthProvider";
import { AgentLimit } from "./AgentLimit";
import {
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  Dialog,
  Drawer,
  ErrorState,
  Field,
  Input,
  LoadingBlock,
  Notice,
  PageHeader,
  Select,
  StatTile,
  StatusPill,
  Tabs,
  type Tone,
  Textarea,
} from "../../components/kit";
import { credits as creditText, dateOnly } from "../../lib/format";
import { CompanyReminder } from "../legal/CompanyReminder";

type Tab = "businesses" | "numbers" | "plans" | "packs" | "providers" | "rules";

const KYC_TONE: Record<KycStatus, Tone> = {
  approved: "ok",
  submitted: "warn",
  rejected: "bad",
  not_started: "neutral",
};
const KYC_WORD: Record<KycStatus, string> = {
  approved: "Approved",
  submitted: "Waiting for review",
  rejected: "Rejected",
  not_started: "Not started",
};
const HEADER_WORD: Record<HeaderStatus, string> = {
  approved: "Approved",
  pending: "Waiting",
  rejected: "Rejected",
  not_required: "Not needed",
};
const HEADER_TONE: Record<HeaderStatus, Tone> = {
  approved: "ok",
  pending: "warn",
  rejected: "bad",
  not_required: "ok",
};

const num = (n: number | string) =>
  Number(n).toLocaleString("en-IN", { maximumFractionDigits: 1 });
const rupees = (n: number | string) =>
  Number(n) === 0 ? "Free" : `₹${num(n)}`;

function Th({ children, right }: { children: ReactNode; right?: boolean }) {
  return (
    <th
      className={`px-4 py-2 text-xs font-medium text-muted ${right ? "text-right" : "text-left"}`}
    >
      {children}
    </th>
  );
}

function Errors({ error }: { error: unknown }) {
  return error ? <Notice tone="bad" lines={errorLines(error)} /> : null;
}

// ---------------------------------------------------------------- businesses

function Businesses({ onOpen }: { onOpen: (id: string) => void }) {
  const orgs = useQuery({
    queryKey: ["admin", "orgs"],
    queryFn: listAdminOrgs,
  });
  const [q, setQ] = useState("");
  const [kyc, setKyc] = useState<"" | KycStatus>("");
  if (orgs.isPending) return <LoadingBlock rows={5} />;
  if (orgs.isError)
    return (
      <ErrorState error={orgs.error} onRetry={() => void orgs.refetch()} />
    );
  const needle = q.trim().toLowerCase();
  const shown = orgs.data.filter(
    (o) =>
      (!kyc || o.kyc_status === kyc) &&
      (!needle ||
        `${o.name} ${o.slug} ${o.owner_email ?? ""}`
          .toLowerCase()
          .includes(needle)),
  );
  return (
    <Card bodyClassName="p-0">
      <div className="flex flex-wrap gap-3 border-b border-line p-4">
        <Input
          aria-label="Search businesses"
          placeholder="Search by name or owner email"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="h-9 max-w-xs"
        />
        <Select
          aria-label="KYC status"
          value={kyc}
          onChange={(e) => setKyc(e.target.value as "" | KycStatus)}
          className="h-9 w-48"
          active={Boolean(kyc)}
        >
          <option value="">Any KYC status</option>
          {(Object.keys(KYC_WORD) as KycStatus[]).map((k) => (
            <option key={k} value={k}>
              {KYC_WORD[k]}
            </option>
          ))}
        </Select>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr>
              <Th>Business</Th>
              <Th>Plan</Th>
              <Th right>Credits this month</Th>
              <Th>KYC</Th>
              <Th right>Numbers</Th>
              <Th right>Team</Th>
              <Th>Incoming calls</Th>
              <Th>Joined</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((o) => (
              <tr
                key={o.id}
                className="cursor-pointer border-t border-line hover:bg-surface-2"
                onClick={() => onOpen(o.id)}
              >
                <td className="px-4 py-2.5">
                  <button
                    type="button"
                    className="text-left font-medium hover:underline"
                    onClick={() => onOpen(o.id)}
                  >
                    {o.name}
                  </button>
                  <p className="text-xs text-muted">
                    {o.owner_email ?? "No owner"}
                  </p>
                </td>
                <td className="px-4 py-2.5">{o.plan_name}</td>
                <td className="px-4 py-2.5 text-right tabular-nums">
                  {creditText(o.credits_used)} / {num(o.credits_limit)}
                </td>
                <td className="px-4 py-2.5">
                  <StatusPill tone={KYC_TONE[o.kyc_status]}>
                    {KYC_WORD[o.kyc_status]}
                  </StatusPill>
                </td>
                <td className="px-4 py-2.5 text-right tabular-nums">
                  {o.numbers}
                  {o.numbers_waiting > 0 && (
                    <span className="block text-xs text-warn">
                      {o.numbers_waiting} waiting
                    </span>
                  )}
                </td>
                <td className="px-4 py-2.5 text-right tabular-nums">
                  {o.members}
                </td>
                <td className="px-4 py-2.5">
                  <InboundUntil until={o.inbound_until} />
                </td>
                <td className="px-4 py-2.5 text-muted">
                  {dateOnly(o.created_at)}
                </td>
              </tr>
            ))}
            {shown.length === 0 && (
              <tr>
                <td colSpan={8} className="px-4 py-8 text-center text-muted">
                  No businesses match.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** Rejecting always needs a reason: the business reads it on its page and in the email. */
function RejectDialog({
  title,
  onClose,
  onReject,
}: {
  title: string;
  onClose: () => void;
  onReject: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <Dialog open onClose={onClose} title={title}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          onReject(reason.trim());
          onClose();
        }}
      >
        <Field label="Why?" hint="The business reads this on its page and in the email.">
          {(p) => (
            <Textarea
              {...p}
              rows={3}
              required
              maxLength={300}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="danger"
            disabled={reason.trim().length < 3}
          >
            Reject
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function NumberControls({ orgId, n }: { orgId: string; n: PhoneNumber }) {
  const qc = useQueryClient();
  const edit = useMutation({
    mutationFn: (body: NumberChange) => editOrgNumber(orgId, n.id, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin"] }),
  });
  const [confirm, setConfirm] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const remove = useMutation({
    mutationFn: () => removeOrgNumber(orgId, n.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin"] }),
  });
  return (
    <div className="flex flex-wrap items-center gap-2">
      {n.dlt_header_status === "not_required" ? (
        <StatusPill tone="ok">No DLT header needed</StatusPill>
      ) : (
        <Select
          aria-label={`${n.series === "landline" ? "Is this their number?" : "DLT header for"} ${n.e164}`}
          className="h-8 w-48 text-xs"
          value={n.dlt_header_status}
          onChange={(e) => {
            const to = e.target.value as HeaderStatus;
            if (to === "rejected") setRejecting(true);
            else edit.mutate({ dlt_header_status: to });
          }}
        >
          {(["pending", "approved", "rejected"] as const).map((s) => (
            <option key={s} value={s}>
              {n.series === "landline" ? "Owner check" : "Header"}: {HEADER_WORD[s]}
            </option>
          ))}
        </Select>
      )}
      <Checkbox
        label="A2P declared"
        checked={n.a2p_declared}
        onChange={(e) => edit.mutate({ a2p_declared: e.target.checked })}
      />
      <Select
        aria-label={`Status of ${n.e164}`}
        className="h-8 w-28 text-xs"
        value={n.status}
        onChange={(e) =>
          edit.mutate({ status: e.target.value as "active" | "inactive" })
        }
      >
        <option value="active">On</option>
        <option value="inactive">Off</option>
      </Select>
      <Button
        size="sm"
        variant="danger"
        disabled={remove.isPending}
        onClick={() => setConfirm(true)}
      >
        Unlink
      </Button>
      {n.dlt_header_status === "rejected" && n.reject_reason && (
        <span className="basis-full text-xs text-muted">
          Rejected: {n.reject_reason}
        </span>
      )}
      {rejecting && (
        <RejectDialog
          title={`Reject ${n.e164}`}
          onClose={() => setRejecting(false)}
          onReject={(reason) =>
            edit.mutate({ dlt_header_status: "rejected", reason })
          }
        />
      )}
      <ConfirmDialog
        open={confirm}
        onClose={() => setConfirm(false)}
        onConfirm={() => {
          setConfirm(false);
          remove.mutate();
        }}
        title={`Unlink ${n.e164}?`}
        confirmLabel="Unlink"
        danger
      >
        <p className="text-sm">The number leaves this business. Past calls stay. It can then be added to another business. A campaign still using it must be stopped first.</p>
      </ConfirmDialog>
      {remove.isError && <p className="w-full text-xs text-bad">{errorLines(remove.error).join(" ")}</p>}
      {edit.isError && (
        <p className="w-full text-xs text-bad">
          {errorLines(edit.error).join(" ")}
        </p>
      )}
    </div>
  );
}

function OrgDrawer({
  orgId,
  onClose,
}: {
  orgId: string | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const detail = useQuery({
    queryKey: ["admin", "org", orgId],
    queryFn: () => getAdminOrg(orgId ?? ""),
    enabled: Boolean(orgId),
  });
  const plans = useQuery({
    queryKey: ["admin", "plans"],
    queryFn: listAdminPlans,
    enabled: Boolean(orgId),
  });
  const done = () => void qc.invalidateQueries({ queryKey: ["admin"] });
  const review = useMutation({
    mutationFn: (b: Parameters<typeof reviewCompliance>[1]) =>
      reviewCompliance(orgId ?? "", b),
    onSuccess: done,
  });
  const [rejecting, setRejecting] = useState(false);
  const plan = useMutation({
    mutationFn: (code: string) => setOrgPlan(orgId ?? "", code),
    onSuccess: done,
  });
  const [credits, setCredits] = useState("");
  const [note, setNote] = useState("");
  const grant = useMutation({
    mutationFn: () => grantCredits(orgId ?? "", Number(credits), note),
    onSuccess: () => {
      setCredits("");
      setNote("");
      done();
    },
  });
  const [left, setLeft] = useState("");
  const setTo = useMutation({
    mutationFn: () => setCreditsLeft(orgId ?? "", Number(left), note),
    onSuccess: () => {
      setLeft("");
      setNote("");
      done();
    },
  });
  const [addonDays, setAddonDays] = useState("30");
  const addon = useMutation({
    mutationFn: () => grantAddon(orgId ?? "", "inbound", Number(addonDays), ""),
    onSuccess: done,
  });
  const [newNumber, setNewNumber] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const add = useMutation({
    mutationFn: () =>
      addOrgNumber(orgId ?? "", {
        number: newNumber,
        label: newLabel,
        a2p_declared: true,
        dlt_header_status: "approved",
      }),
    onSuccess: () => {
      setNewNumber("");
      setNewLabel("");
      done();
    },
  });

  const d = detail.data;
  return (
    <Drawer
      open={Boolean(orgId)}
      onClose={onClose}
      title={d?.org.name ?? "Business"}
      width="44rem"
    >
      {detail.isPending ? (
        <LoadingBlock rows={6} />
      ) : detail.isError ? (
        <ErrorState
          error={detail.error}
          onRetry={() => void detail.refetch()}
        />
      ) : d ? (
        <div className="flex flex-col gap-5">
          <p className="text-sm text-muted">
            {d.org.owner_email ?? "No owner"} · {d.org.members} in team · joined{" "}
            {dateOnly(d.org.created_at)}
          </p>

          <Card title="Compliance">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
              <dt className="text-muted">KYC</dt>
              <dd>
                <StatusPill tone={KYC_TONE[d.profile.kyc_status]}>
                  {KYC_WORD[d.profile.kyc_status]}
                </StatusPill>
                {d.profile.kyc_reject_reason && (
                  <span className="mt-1 block text-xs text-muted">
                    {d.profile.kyc_reject_reason}
                  </span>
                )}
              </dd>
              <dt className="text-muted">Document</dt>
              <dd>
                {d.profile.kyc_document_type?.toUpperCase() ?? "—"}{" "}
                {d.profile.kyc_reference ?? ""}
              </dd>
              <dt className="text-muted">A2P declaration</dt>
              <dd>
                {d.profile.a2p_declaration_status === "confirmed"
                  ? `Confirmed ${d.profile.a2p_declared_at ?? ""}`
                  : "Not declared"}
              </dd>
              <dt className="text-muted">DLT entity (PE) ID</dt>
              <dd>{d.profile.dlt_pe_id ?? "—"}</dd>
              <dt className="text-muted">BFSI</dt>
              <dd>
                {d.profile.is_bfsi
                  ? (d.profile.bfsi_regulator ?? "yes").toUpperCase()
                  : "No"}
              </dd>
            </dl>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button
                size="sm"
                onClick={() => review.mutate({ kyc_status: "approved" })}
                disabled={
                  review.isPending || d.profile.kyc_status === "approved"
                }
              >
                Approve KYC
              </Button>
              <Button
                size="sm"
                variant="danger"
                onClick={() => setRejecting(true)}
                disabled={
                  review.isPending || d.profile.kyc_status === "rejected"
                }
              >
                Reject KYC
              </Button>
              <Button
                size="sm"
                variant="secondary"
                onClick={() =>
                  review.mutate({
                    a2p_declaration_status:
                      d.profile.a2p_declaration_status === "confirmed"
                        ? "not_declared"
                        : "confirmed",
                  })
                }
                disabled={review.isPending}
              >
                {d.profile.a2p_declaration_status === "confirmed"
                  ? "Undo A2P declaration"
                  : "Mark A2P declared"}
              </Button>
            </div>
            {rejecting && (
              <RejectDialog
                title="Reject the documents"
                onClose={() => setRejecting(false)}
                onReject={(reason) =>
                  review.mutate({ kyc_status: "rejected", reason })
                }
              />
            )}
            <div className="mt-3">
              <Errors error={review.error} />
            </div>
          </Card>

          <Card title="Plan and credits">
            <p className="mb-3 text-sm">
              On <b>{d.org.plan_name}</b>, with{" "}
              <b>{creditText(Math.max(0, d.org.credits_limit - d.org.credits_used))}</b> credits
              left. Used {creditText(d.org.credits_used)} of{" "}
              {num(d.org.credits_limit)} credits this month.
              {d.org.paid_until && ` The plan is paid until ${dateOnly(d.org.paid_until)}.`}
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Plan">
                {(props) => (
                  <Select
                    {...props}
                    value={d.org.plan_code}
                    onChange={(e) => plan.mutate(e.target.value)}
                    disabled={plan.isPending || !plans.data}
                  >
                    {(
                      plans.data ?? [
                        {
                          code: d.org.plan_code,
                          name: d.org.plan_name,
                          price_inr_month: "0",
                          active: true,
                        } as AdminPlan,
                      ]
                    )
                      .filter((p) => p.active || p.code === d.org.plan_code)
                      .map((p) => (
                        <option key={p.code} value={p.code}>
                          {p.name} · {rupees(p.price_inr_month)}
                        </option>
                      ))}
                  </Select>
                )}
              </Field>
              <form
                className="flex items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  grant.mutate();
                }}
              >
                <Field label="Add free credits">
                  {(props) => (
                    <Input
                      {...props}
                      type="number"
                      min={1}
                      max={1000000}
                      required
                      value={credits}
                      onChange={(e) => setCredits(e.target.value)}
                      placeholder="e.g. 100"
                    />
                  )}
                </Field>
                <Button
                  type="submit"
                  variant="secondary"
                  disabled={grant.isPending || !credits}
                >
                  Add
                </Button>
              </form>
              <form
                className="flex items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  setTo.mutate();
                }}
              >
                <Field label="Or set credits left to">
                  {(props) => (
                    <Input
                      {...props}
                      type="number"
                      min={0}
                      max={1000000}
                      required
                      value={left}
                      onChange={(e) => setLeft(e.target.value)}
                      placeholder="e.g. 50, or 0 for none"
                    />
                  )}
                </Field>
                <Button type="submit" variant="secondary" disabled={setTo.isPending || !left}>
                  Set
                </Button>
              </form>
            </div>
            <p className="mt-3 text-xs text-muted">
              This changes only this business. If you change both, change the plan first, then the
              credits. Extra credits last until this billing month ends.
            </p>
            <div className="mt-3">
              <Input
                aria-label="Note for the credits"
                placeholder="Note (optional, saved in the audit log)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={120}
              />
            </div>
            <div className="mt-3 flex flex-col gap-2">
              <Errors error={plan.error} />
              <Errors error={grant.error} />
              <Errors error={setTo.error} />
            </div>
          </Card>

          {d.refunds.length > 0 && (
            <Card title="Refunds">
              <ul className="flex flex-col gap-3 text-sm">
                {d.refunds.map((r) => (
                  <li key={r.id}>
                    <p className="font-medium">
                      {rupees(r.refunded_paise / 100)} of {rupees(r.amount_paise / 100)} paid back ·{" "}
                      {r.kind === "credits" ? `${r.credits} credits` : `${r.pack} (${r.kind === "plan" ? "plan" : "add-on"})`}
                    </p>
                    <p className="text-xs text-muted">
                      {dateOnly(r.refunded_at)} · {r.payment_id ?? "no payment ID"} ·{" "}
                      {r.refunded_paise < r.amount_paise
                        ? "Part of the money: no credits were taken back. Change them above if needed."
                        : r.kind === "credits"
                          ? `${r.credits_taken_back} unused credits taken back.`
                          : "What it gave still runs. Change the plan here if it should stop."}
                    </p>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <AgentLimit key={d.org.agents_limit_own ?? "plan"} org={d.org} />

          <Card title="Incoming calls add-on">
            <p className="mb-3 flex items-center gap-2 text-sm">
              <InboundUntil until={d.org.inbound_until} />
            </p>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                addon.mutate();
              }}
            >
              <Field label="Give free days">
                {(props) => (
                  <Input
                    {...props}
                    type="number"
                    min={1}
                    max={366}
                    required
                    value={addonDays}
                    onChange={(e) => setAddonDays(e.target.value)}
                  />
                )}
              </Field>
              <Button type="submit" variant="secondary" disabled={addon.isPending || !addonDays}>
                Give days
              </Button>
            </form>
            <p className="mt-2 text-xs text-muted">
              Free days add on after any time already paid. The business can also buy it on Billing.
            </p>
            <div className="mt-2">
              <Errors error={addon.error} />
            </div>
          </Card>

          <Card title={`Calling numbers (${d.numbers.length})`}>
            <ul className="flex flex-col divide-y divide-line">
              {d.numbers.map((n) => (
                <li key={n.id} className="py-3">
                  <p className="font-medium tabular-nums">
                    {n.e164}{" "}
                    <span className="text-xs font-normal text-muted">
                      {n.label || n.series}
                    </span>
                  </p>
                  <div className="mt-1.5">
                    <NumberControls orgId={d.org.id} n={n} />
                  </div>
                </li>
              ))}
              {d.numbers.length === 0 && (
                <li className="py-3 text-sm text-muted">
                  No calling numbers yet.
                </li>
              )}
            </ul>
            <form
              className="mt-4 flex flex-wrap items-end gap-2 border-t border-line pt-4"
              onSubmit={(e) => {
                e.preventDefault();
                add.mutate();
              }}
            >
              <Field label="Give this business a number">
                {(props) => (
                  <Input
                    {...props}
                    required
                    value={newNumber}
                    onChange={(e) => setNewNumber(e.target.value)}
                    placeholder="1601234567 or 080 4567 8901"
                  />
                )}
              </Field>
              <Field label="Label">
                {(props) => (
                  <Input
                    {...props}
                    value={newLabel}
                    onChange={(e) => setNewLabel(e.target.value)}
                    placeholder="Optional"
                  />
                )}
              </Field>
              <Button
                type="submit"
                icon={<Plus className="size-4" aria-hidden />}
                disabled={add.isPending || !newNumber.trim()}
              >
                Add number
              </Button>
            </form>
            <p className="mt-2 text-xs text-muted">
              Numbers you add here start with the DLT header approved and the
              A2P declaration ticked.
            </p>
            <div className="mt-2">
              <Errors error={add.error} />
            </div>
          </Card>
        </div>
      ) : null}
    </Drawer>
  );
}

// ---------------------------------------------------------------- numbers

function Numbers({ onOpen }: { onOpen: (id: string) => void }) {
  const numbers = useQuery({
    queryKey: ["admin", "numbers"],
    queryFn: listAdminNumbers,
  });
  const [waitingOnly, setWaitingOnly] = useState(false);
  if (numbers.isPending) return <LoadingBlock rows={5} />;
  if (numbers.isError)
    return (
      <ErrorState
        error={numbers.error}
        onRetry={() => void numbers.refetch()}
      />
    );
  const shown = waitingOnly
    ? numbers.data.filter((n) => n.dlt_header_status === "pending")
    : numbers.data;
  return (
    <Card
      title={`All calling numbers (${numbers.data.length})`}
      action={
        <Checkbox
          label="Only numbers waiting for a review"
          checked={waitingOnly}
          onChange={(e) => setWaitingOnly(e.target.checked)}
        />
      }
      bodyClassName="p-0"
    >
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr>
              <Th>Number</Th>
              <Th>Business</Th>
              <Th>Series</Th>
              <Th>DLT header</Th>
              <Th>Review</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((n) => (
              <tr key={n.id} className="border-t border-line align-top">
                <td className="px-4 py-2.5">
                  <p className="font-medium tabular-nums">{n.e164}</p>
                  <p className="text-xs text-muted">{n.label}</p>
                </td>
                <td className="px-4 py-2.5">
                  <button
                    type="button"
                    className="hover:underline"
                    onClick={() => onOpen(n.organization_id)}
                  >
                    {n.organization_name}
                  </button>
                </td>
                <td className="px-4 py-2.5">
                  {n.series}
                  <p className="text-xs text-muted">
                    {n.allowed_categories.join(", ") || "—"}
                  </p>
                </td>
                <td className="px-4 py-2.5">
                  <StatusPill tone={HEADER_TONE[n.dlt_header_status]}>
                    {HEADER_WORD[n.dlt_header_status]}
                  </StatusPill>
                </td>
                <td className="px-4 py-2.5">
                  <NumberControls orgId={n.organization_id} n={n} />
                </td>
              </tr>
            ))}
            {shown.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-muted">
                  No numbers here.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- plans

const PLAN_FIELDS: {
  key: keyof Omit<PlanInput, "code" | "name" | "active">;
  label: string;
}[] = [
  { key: "price_inr_month", label: "Price (₹ / month)" },
  { key: "minutes_per_month", label: "Credits / month (free plan: one time)" },
  { key: "max_concurrent_calls", label: "Calls at once" },
  { key: "max_agents", label: "Agents" },
  { key: "max_seats", label: "Team seats" },
];

function PlanEditor({
  plan,
  onDone,
}: {
  plan: AdminPlan | null;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const [p, setP] = useState<PlanInput>(
    plan ?? {
      code: "",
      name: "",
      price_inr_month: "0",
      minutes_per_month: 100,
      max_concurrent_calls: 2,
      max_agents: 3,
      max_seats: 3,
      active: true,
    },
  );
  const save = useMutation({
    mutationFn: () => {
      const body = { ...p, price_inr_month: String(p.price_inr_month) };
      if (plan) {
        const { code: _code, ...rest } = body;
        return updateAdminPlan(plan.code, rest);
      }
      return createAdminPlan(body);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["admin"] });
      void qc.invalidateQueries({ queryKey: ["billing-plans"] });
      onDone();
    },
  });
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="Code"
          hint="Lowercase letters, numbers, - or _. Can't be changed later."
        >
          {(props) => (
            <Input
              {...props}
              required
              disabled={Boolean(plan)}
              pattern="[a-z0-9_\-]{2,20}"
              value={p.code}
              onChange={(e) => setP({ ...p, code: e.target.value })}
            />
          )}
        </Field>
        <Field label="Name">
          {(props) => (
            <Input
              {...props}
              required
              maxLength={80}
              value={p.name}
              onChange={(e) => setP({ ...p, name: e.target.value })}
            />
          )}
        </Field>
        {PLAN_FIELDS.map((f) => (
          <Field key={f.key} label={f.label}>
            {(props) => (
              <Input
                {...props}
                type="number"
                required
                min={
                  f.key === "price_inr_month" || f.key === "minutes_per_month"
                    ? 0
                    : 1
                }
                step={f.key === "price_inr_month" ? "0.01" : "1"}
                value={p[f.key]}
                onChange={(e) =>
                  setP({
                    ...p,
                    [f.key]:
                      f.key === "price_inr_month"
                        ? e.target.value
                        : Number(e.target.value),
                  })
                }
              />
            )}
          </Field>
        ))}
      </div>
      <Checkbox
        label="On sale (businesses can pick it)"
        checked={p.active}
        onChange={(e) => setP({ ...p, active: e.target.checked })}
      />
      <Errors error={save.error} />
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>
          {plan ? "Save plan" : "Create plan"}
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function Plans() {
  const plans = useQuery({
    queryKey: ["admin", "plans"],
    queryFn: listAdminPlans,
  });
  const [editing, setEditing] = useState<AdminPlan | "new" | null>(null);
  if (plans.isPending) return <LoadingBlock rows={4} />;
  if (plans.isError)
    return (
      <ErrorState error={plans.error} onRetry={() => void plans.refetch()} />
    );
  return (
    <div className="flex flex-col gap-4">
      <Card
        title="Plans and prices"
        action={
          <Button
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setEditing("new")}
          >
            New plan
          </Button>
        }
        bodyClassName="p-0"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr>
                <Th>Plan</Th>
                <Th right>Price / month</Th>
                <Th right>Credits</Th>
                <Th right>Calls at once</Th>
                <Th right>Agents</Th>
                <Th right>Seats</Th>
                <Th right>Businesses</Th>
                <Th>Status</Th>
                <Th> </Th>
              </tr>
            </thead>
            <tbody>
              {plans.data.map((p) => (
                <tr key={p.code} className="border-t border-line">
                  <td className="px-4 py-2.5">
                    <p className="font-medium">{p.name}</p>
                    <p className="text-xs text-muted">{p.code}</p>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {rupees(p.price_inr_month)}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {num(p.minutes_per_month)}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {p.max_concurrent_calls}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {p.max_agents}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {p.max_seats}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">
                    {p.businesses}
                  </td>
                  <td className="px-4 py-2.5">
                    <StatusPill tone={p.active ? "ok" : "neutral"}>
                      {p.active ? "On sale" : "Hidden"}
                    </StatusPill>
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => setEditing(p)}
                    >
                      Edit
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {editing && (
        <Card title={editing === "new" ? "New plan" : `Edit ${editing.name}`}>
          <PlanEditor
            key={editing === "new" ? "new" : editing.code}
            plan={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        </Card>
      )}
      <p className="text-xs text-muted">
        A price change applies to every business on the plan from now on. Hide a
        plan instead of deleting it: businesses on it stay on it.
      </p>
    </div>
  );
}

// ---------------------------------------------------------------- credit packs

function PacksEditor({
  initial,
  saved,
}: {
  initial: AdminPack[];
  saved: boolean;
}) {
  const qc = useQueryClient();
  const [packs, setPacks] = useState<AdminPack[]>(initial);
  const save = useMutation({
    mutationFn: () => saveAdminPacks(packs),
    onSuccess: (r) => {
      qc.setQueryData(["admin", "packs"], r);
      void qc.invalidateQueries({ queryKey: ["credit-packs"] });
    },
  });
  const set = (i: number, patch: Partial<AdminPack>) =>
    setPacks(packs.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  return (
    <Card title="Credit packs on sale">
      {!saved && (
        <Notice
          tone="info"
          lines={[
            "These are the starting packs. Save your own here to replace them.",
          ]}
          className="mb-4"
        />
      )}
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {packs.map((p, i) => (
          <div
            key={i}
            className="grid grid-cols-[1fr_1fr_1fr_auto] items-end gap-3"
          >
            <Field label="Code">
              {(props) => (
                <Input
                  {...props}
                  required
                  pattern="[a-z0-9_\-]{2,20}"
                  value={p.code}
                  onChange={(e) => set(i, { code: e.target.value })}
                />
              )}
            </Field>
            <Field label="Credits">
              {(props) => (
                <Input
                  {...props}
                  type="number"
                  min={1}
                  required
                  value={p.credits}
                  onChange={(e) => set(i, { credits: Number(e.target.value) })}
                />
              )}
            </Field>
            <Field label="Price (₹)">
              {(props) => (
                <Input
                  {...props}
                  type="number"
                  min={1}
                  required
                  value={p.rupees}
                  onChange={(e) => set(i, { rupees: Number(e.target.value) })}
                />
              )}
            </Field>
            <Button
              variant="ghost"
              aria-label={`Remove pack ${p.code}`}
              onClick={() => setPacks(packs.filter((_, j) => j !== i))}
              disabled={packs.length === 1}
            >
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </div>
        ))}
        <div className="flex gap-2">
          <Button
            variant="secondary"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() =>
              setPacks([...packs, { code: "", credits: 100, rupees: 499 }])
            }
            disabled={packs.length >= 10}
          >
            Add pack
          </Button>
          <Button type="submit" disabled={save.isPending}>
            Save packs
          </Button>
        </div>
        {save.isSuccess && (
          <Notice
            tone="ok"
            lines={["Saved. Businesses see the new packs in Billing."]}
          />
        )}
        <Errors error={save.error} />
      </form>
      <p className="mt-3 text-xs text-muted">
        1 credit = 1 minute of calls. Credits bought add to the month they are
        bought in.
      </p>
    </Card>
  );
}

function Packs() {
  const packs = useQuery({
    queryKey: ["admin", "packs"],
    queryFn: getAdminPacks,
  });
  if (packs.isPending) return <LoadingBlock rows={3} />;
  if (packs.isError)
    return (
      <ErrorState error={packs.error} onRetry={() => void packs.refetch()} />
    );
  return (
    <div className="flex flex-col gap-4">
      <AddonPrices />
      <PacksEditor
        key={JSON.stringify(packs.data.packs)}
        initial={packs.data.packs}
        saved={packs.data.saved}
      />
    </div>
  );
}

function InboundUntil({ until }: { until: string | null }) {
  const [now] = useState(() => Date.now());
  if (!until) return <StatusPill tone="neutral">Not bought</StatusPill>;
  const active = new Date(until).getTime() > now;
  return (
    <StatusPill tone={active ? "ok" : "bad"}>
      {active ? `Until ${dateOnly(until)}` : `Ended ${dateOnly(until)}`}
    </StatusPill>
  );
}

function AddonPriceRow({ code, name, rupees, days, required }: { code: string; name: string; rupees: number; days: number; required: boolean }) {
  const qc = useQueryClient();
  const [r, setR] = useState(String(rupees));
  const [d, setD] = useState(String(days));
  const save = useMutation({
    mutationFn: () => saveAdminAddon(code, Number(r), Number(d)),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin", "addons"] }),
  });
  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <p className="w-full font-medium">
        {name} {!required && <span className="text-xs font-normal text-muted">(free on this server: INBOUND_ADDON_REQUIRED=false)</span>}
      </p>
      <Field label="Price (₹)">
        {(props) => <Input {...props} type="number" min={1} required value={r} onChange={(e) => setR(e.target.value)} />}
      </Field>
      <Field label="Days per payment">
        {(props) => <Input {...props} type="number" min={1} max={366} required value={d} onChange={(e) => setD(e.target.value)} />}
      </Field>
      <Button type="submit" disabled={save.isPending}>
        Save price
      </Button>
      {save.isSuccess && <p className="w-full text-xs text-ok">Saved. Businesses pay this from their next purchase.</p>}
      <div className="w-full">
        <Errors error={save.error} />
      </div>
    </form>
  );
}

function AddonPrices() {
  const addons = useQuery({ queryKey: ["admin", "addons"], queryFn: listAdminAddons });
  if (addons.isPending) return <LoadingBlock rows={2} />;
  if (addons.isError) return <ErrorState error={addons.error} onRetry={() => void addons.refetch()} />;
  return (
    <Card title="Monthly add-ons">
      <div className="flex flex-col gap-5">
        {addons.data.map((a) => (
          <AddonPriceRow key={`${a.code}-${a.rupees}-${a.days}`} {...a} />
        ))}
      </div>
      <p className="mt-3 text-xs text-muted">
        Incoming calls are answered only while a business has this add-on. Each payment adds these days after any time already paid.
      </p>
    </Card>
  );
}

// ---------------------------------------------------------------- providers

const ROLES: { key: ProviderRole; label: string; hint: string }[] = [
  { key: "stt", label: "Listens (speech to text)", hint: "Turns the caller's speech into text." },
  { key: "llm", label: "Thinks (AI model)", hint: "Decides what the agent says." },
  { key: "tts", label: "Speaks (text to speech)", hint: "Turns the reply into a voice." },
];

function ProvidersEditor({ initial }: { initial: AdminProviders }) {
  const qc = useQueryClient();
  const [chosen, setChosen] = useState(initial.chosen);
  const save = useMutation({
    mutationFn: () => saveAdminProviders(chosen),
    onSuccess: (r) => qc.setQueryData(["admin", "providers"], r),
  });
  return (
    <Card title="Providers for every business">
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <p className="text-sm text-muted">
          What you pick here runs every agent of every business, from their next call. Businesses can't see or change it.
        </p>
        <div className="grid gap-4 md:grid-cols-3">
          {ROLES.map(({ key, label, hint }) => (
            <Field key={key} label={label} hint={hint}>
              {(props) => (
                <Select
                  {...props}
                  value={`${chosen[key].provider}/${chosen[key].model}`}
                  onChange={(e) => {
                    const [provider = "", ...rest] = e.target.value.split("/");
                    save.reset();
                    setChosen({ ...chosen, [key]: { provider, model: rest.join("/") } });
                  }}
                >
                  {initial.options[key].map((o) => (
                    <option key={`${o.provider}/${o.model}`} value={`${o.provider}/${o.model}`}>
                      {o.label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ))}
        </div>
        <Errors error={save.error} />
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={save.isPending}>
            Save for everyone
          </Button>
          {save.isSuccess && <p className="text-xs text-ok">Saved. New calls use this now.</p>}
        </div>
      </form>
    </Card>
  );
}

function ProvidersTab() {
  const q = useQuery({ queryKey: ["admin", "providers"], queryFn: getAdminProviders });
  if (q.isPending) return <LoadingBlock rows={3} />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <ProvidersEditor initial={q.data} />;
}

// ---------------------------------------------------------------- platform rules

const RULE_WORDS: Record<string, string> = {
  calling_window: "Platform calling hours (India time)",
  consent_days_promotional: "Promotional consent lasts (days)",
  consent_days_service: "Service consent lasts (days)",
  consent_minutes_transactional: "Transactional consent lasts (minutes)",
  dnd_mode: "Do-not-disturb (DND) check",
  allow_landline_commercial: "Landlines may make commercial calls",
  telephony_provider: "Phone provider",
  payments_on: "Razorpay payments switched on",
  self_serve_plans: "Businesses may switch plans themselves",
  instant_page_credits: "Credits to build a lead page",
};

/** The one mode there is (settings.dnd_mode). */
const DND_WORDS = "When in doubt, don't call";

function Rules({
  platform,
}: {
  platform: Record<string, string | number | boolean>;
}) {
  return (
    <Card title="Platform rules">
      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
        {Object.entries(platform).map(([k, v]) => (
          <div
            key={k}
            className="flex justify-between gap-3 border-b border-line py-1.5"
          >
            <dt className="text-muted">{RULE_WORDS[k] ?? k}</dt>
            <dd className="font-medium">
              {k === "dnd_mode" ? DND_WORDS : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-4 text-xs text-muted">
        These are set on the server: whoever looks after it can change them.
        Documents and DLT headers of each business are approved from the
        Businesses and Numbers tabs.
      </p>
    </Card>
  );
}

// ---------------------------------------------------------------- page

export function AdminPage() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const [tab, setTab] = useState<Tab>("businesses");
  const [openOrg, setOpenOrg] = useState<string | null>(null);
  const summary = useQuery({
    queryKey: ["admin", "summary"],
    queryFn: getAdminSummary,
    enabled: Boolean(me?.platform_admin),
  });
  if (!me?.platform_admin) return <Navigate to="/" replace />;
  const s = summary.data;
  return (
    <>
      <PageHeader title={t("admin.title")} subtitle={t("admin.subtitle")} />
      <CompanyReminder className="mb-6" />
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Businesses"
          value={s ? s.businesses : "…"}
          note={s ? `${s.users} people signed up` : undefined}
        />
        <StatTile
          label="KYC waiting for review"
          value={s ? s.kyc_waiting : "…"}
        />
        <StatTile label="Calling numbers" value={s ? s.numbers : "…"} />
        <StatTile
          label="DLT headers waiting"
          value={s ? s.numbers_waiting : "…"}
        />
      </div>
      <Tabs<Tab>
        label="Admin sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "businesses", label: "Businesses" },
          { value: "numbers", label: "Numbers" },
          { value: "plans", label: "Plans & prices" },
          { value: "packs", label: "Credit packs" },
          { value: "providers", label: "Providers" },
          { value: "rules", label: "Platform rules" },
        ]}
      >
        <div className="pt-4">
          {tab === "businesses" && <Businesses onOpen={setOpenOrg} />}
          {tab === "numbers" && <Numbers onOpen={setOpenOrg} />}
          {tab === "plans" && <Plans />}
          {tab === "packs" && <Packs />}
          {tab === "providers" && <ProvidersTab />}
          {tab === "rules" &&
            (s ? <Rules platform={s.platform} /> : <LoadingBlock rows={4} />)}
        </div>
      </Tabs>
      <OrgDrawer orgId={openOrg} onClose={() => setOpenOrg(null)} />
    </>
  );
}
