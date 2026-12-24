import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { assignableRoles, atLeast, resendVerification, type Role } from "../../api/auth";
import { errorLines } from "../../api/client";
import { changeRole, createInvitation, listInvitations, listMembers, removeMember, revokeInvitation, type Invitation, type Member } from "../../api/orgs";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, ConfirmDialog, ErrorState, Field, Input, LoadingBlock, Notice, PageHeader, Select, StatusPill } from "../../components/kit";
import { dateOnly } from "../../lib/format";

function useRoleLabel() {
  const { t } = useTranslation();
  return (r: string) => t(`roles.${r}`, { defaultValue: r });
}

function InviteForm({ actor }: { actor: Role }) {
  const { t } = useTranslation();
  const role_ = useRoleLabel();
  const qc = useQueryClient();
  const { me } = useAuth();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const invite = useMutation({
    mutationFn: () => createInvitation(email, role),
    onSuccess: (inv) => {
      setSentTo(inv.email);
      setEmail("");
      void qc.invalidateQueries({ queryKey: ["invitations"] });
    },
  });
  const resend = useMutation({ mutationFn: resendVerification });
  if (!me?.user.email_verified)
    return (
      <div className="flex flex-col items-start gap-3">
        <Notice tone="warn" className="w-full" title={t("team.verifyFirst")} lines={[t("team.verifyFirstBody", { email: me?.user.email ?? "" })]} />
        {resend.isSuccess ? (
          <Notice tone="ok" className="w-full" lines={[t("team.resent")]} />
        ) : (
          <Button variant="secondary" disabled={resend.isPending} onClick={() => resend.mutate()}>
            {t(resend.isPending ? "team.sending" : "team.resend")}
          </Button>
        )}
        <Notice tone="bad" className="w-full" lines={resend.isError ? errorLines(resend.error) : []} />
      </div>
    );
  return (
    <form
      noValidate
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setSentTo(null);
        invite.mutate();
      }}
    >
      <Field label={t("team.email")}>
        {(p) => <Input {...p} type="email" required value={email} placeholder="name@company.com" onChange={(e) => setEmail(e.target.value)} />}
      </Field>
      <Field label={t("team.role")} hint={t(`team.can.${role}`)}>
        {(p) => (
          <Select {...p} value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {assignableRoles(actor).map((r) => (
              <option key={r} value={r}>
                {role_(r)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Button type="submit" disabled={invite.isPending || !email.includes("@")}>
        {invite.isPending ? t("team.sending") : t("team.sendInvite")}
      </Button>
      <Notice tone="bad" lines={invite.isError ? errorLines(invite.error) : []} />
      {sentTo && <Notice tone="ok" lines={[t("team.sent", { email: sentTo })]} />}
    </form>
  );
}

function MemberRow({ member, actor, isSelf }: { member: Member; actor: Role; isSelf: boolean }) {
  const { t } = useTranslation();
  const roleLabel = useRoleLabel();
  const qc = useQueryClient();
  const { reload } = useAuth();
  const [confirming, setConfirming] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["members"] });
  const roleMut = useMutation({ mutationFn: (r: Role) => changeRole(member.id, r), onSuccess: refresh });
  const removeMut = useMutation({
    mutationFn: () => removeMember(member.id),
    onSuccess: async () => {
      setConfirming(false);
      if (isSelf) await reload();
      else await refresh();
    },
  });
  const canManage = atLeast(actor, "admin") && (actor === "owner" || member.role !== "owner");
  const options = assignableRoles(actor);
  const error = roleMut.error;
  return (
    <li className="flex flex-col gap-3 px-5 py-3 sm:flex-row sm:items-center">
      <span aria-hidden className="hidden size-9 shrink-0 place-items-center rounded-full bg-accent-soft text-xs font-semibold sm:grid">
        {member.full_name
          .split(/\s+/)
          .map((p) => p[0])
          .slice(0, 2)
          .join("")
          .toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">
          {member.full_name} {isSelf && <span className="text-xs font-normal text-muted">({t("team.you")})</span>}
        </p>
        <p className="truncate text-sm text-muted">{member.email}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {canManage && !isSelf ? (
          <Select
            aria-label={t("team.roleFor", { name: member.full_name })}
            className="h-8 w-32"
            value={member.role}
            disabled={roleMut.isPending}
            onChange={(e) => roleMut.mutate(e.target.value as Role)}
          >
            {(options.includes(member.role) ? options : [member.role, ...options]).map((r) => (
              <option key={r} value={r}>
                {roleLabel(r)}
              </option>
            ))}
          </Select>
        ) : (
          <StatusPill tone={member.role === "owner" ? "ok" : "neutral"}>{roleLabel(member.role)}</StatusPill>
        )}
        <span className="hidden text-xs text-muted md:inline">{t("team.joined", { date: dateOnly(member.joined_at) })}</span>
        {(canManage || isSelf) && (
          <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>
            {isSelf ? t("team.leave") : t("common.remove")}
          </Button>
        )}
      </div>
      {error && <Notice tone="bad" className="w-full" lines={errorLines(error)} />}
      <ConfirmDialog
        open={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={() => removeMut.mutate()}
        busy={removeMut.isPending}
        error={removeMut.error}
        title={isSelf ? t("team.leaveTitle") : t("team.removeTitle", { name: member.full_name })}
        confirmLabel={isSelf ? t("team.leave") : t("common.remove")}
        danger
      >
        {isSelf ? t("team.leaveBody") : t("team.removeBody")}
      </ConfirmDialog>
    </li>
  );
}

function InvitationRow({ inv }: { inv: Invitation }) {
  const { t } = useTranslation();
  const roleLabel = useRoleLabel();
  const qc = useQueryClient();
  const revoke = useMutation({ mutationFn: () => revokeInvitation(inv.id), onSuccess: () => qc.invalidateQueries({ queryKey: ["invitations"] }) });
  return (
    <li className="flex flex-wrap items-center gap-3 px-5 py-3">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{inv.email}</p>
        <p className="text-sm text-muted">
          {roleLabel(inv.role)} · {inv.status === "expired" ? t("team.expired") : t("team.expires", { date: dateOnly(inv.expires_at) })}
        </p>
      </div>
      <StatusPill tone={inv.status === "pending" ? "warn" : "neutral"}>{t(`team.inviteStatus.${inv.status}`, { defaultValue: inv.status })}</StatusPill>
      <Button size="sm" variant="ghost" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
        {t("team.revoke")}
      </Button>
    </li>
  );
}

export function TeamPage() {
  const { t } = useTranslation();
  const { me, org } = useAuth();
  const actor = org?.role ?? "viewer";
  const isAdmin = atLeast(actor, "admin");
  const members = useQuery({ queryKey: ["members"], queryFn: listMembers });
  const invitations = useQuery({ queryKey: ["invitations"], queryFn: listInvitations, enabled: isAdmin });
  return (
    <>
      <PageHeader title={t("team.title")} subtitle={t("team.subtitle", { org: org?.organization_name ?? "" })} />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Card title={t("team.members")} bodyClassName="p-0">
            {members.isPending ? (
              <div className="p-5">
                <LoadingBlock rows={2} />
              </div>
            ) : members.isError ? (
              <div className="p-5">
                <ErrorState error={members.error} onRetry={() => void members.refetch()} />
              </div>
            ) : (
              <ul className="divide-y divide-line">
                {members.data.items.map((m) => (
                  <MemberRow key={m.id} member={m} actor={actor} isSelf={m.user_id === me?.user.id} />
                ))}
              </ul>
            )}
          </Card>
          {isAdmin && (
            <Card title={t("team.pending")} bodyClassName="p-0">
              {invitations.isPending ? (
                <div className="p-5">
                  <LoadingBlock rows={1} />
                </div>
              ) : invitations.isError ? (
                <div className="p-5">
                  <ErrorState error={invitations.error} onRetry={() => void invitations.refetch()} />
                </div>
              ) : invitations.data.items.length === 0 ? (
                <p className="px-5 py-4 text-sm text-muted">{t("team.noPending")}</p>
              ) : (
                <ul className="divide-y divide-line">
                  {invitations.data.items.map((inv) => (
                    <InvitationRow key={inv.id} inv={inv} />
                  ))}
                </ul>
              )}
            </Card>
          )}
        </div>
        {isAdmin && (
          <Card title={t("team.invite")}>
            <InviteForm actor={actor} />
          </Card>
        )}
      </div>
    </>
  );
}
