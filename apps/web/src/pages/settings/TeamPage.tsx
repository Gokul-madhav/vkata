import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { assignableRoles, atLeast, ROLES, type Role } from "../../api/auth";
import { errorLines } from "../../api/client";
import {
  changeRole,
  createInvitation,
  listInvitations,
  listMembers,
  removeMember,
  revokeInvitation,
  type Invitation,
  type Member,
} from "../../api/orgs";
import { useAuth } from "../../auth/AuthProvider";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { PageHeader, Panel } from "../../components/ui/Page";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import {
  controlClass,
  SelectField,
  TextField,
} from "../../components/ui/Field";

const dateFmt = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" });

function InviteForm({ actor }: { actor: Role }) {
  const queryClient = useQueryClient();
  const { me } = useAuth();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const invite = useMutation({
    mutationFn: () => createInvitation(email, role),
    onSuccess: (inv) => {
      setSentTo(inv.email);
      setEmail("");
      void queryClient.invalidateQueries({ queryKey: ["invitations"] });
    },
  });

  if (!me?.user.email_verified) {
    return (
      <Alert tone="warn" title="Verify your email to invite people">
        Use the link we emailed you, or “Resend email” in the banner above.
      </Alert>
    );
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    setSentTo(null);
    invite.mutate();
  }

  return (
    <div className="flex flex-col gap-3">
      <form
        onSubmit={submit}
        className="flex flex-col gap-3"
        noValidate
      >
        <div>
          <TextField
            label="Email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@company.com"
          />
        </div>
        <div>
          <SelectField
            label="Role"
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {assignableRoles(actor).map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </SelectField>
        </div>
        <Button
          type="submit"
          variant="primary"
          disabled={invite.isPending || !email.includes("@")}
        >
          {invite.isPending ? "Sending…" : "Send invite"}
        </Button>
      </form>
      {invite.isError && <ErrorAlert lines={errorLines(invite.error)} />}
      {sentTo && (
        <Alert tone="ok">
          Invitation sent to {sentTo}. The link works for 7 days; inviting the
          same email again replaces it.
        </Alert>
      )}
    </div>
  );
}

function MemberRow({
  member,
  actor,
  isSelf,
}: {
  member: Member;
  actor: Role;
  isSelf: boolean;
}) {
  const queryClient = useQueryClient();
  const { reload } = useAuth();
  const [confirming, setConfirming] = useState(false);
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["members"] });
  const roleMut = useMutation({
    mutationFn: (r: Role) => changeRole(member.id, r),
    onSuccess: refresh,
  });
  const removeMut = useMutation({
    mutationFn: () => removeMember(member.id),
    onSuccess: async () => {
      if (isSelf)
        await reload(); // left the org: memberships change
      else await refresh();
    },
  });
  const canManage =
    atLeast(actor, "admin") && (actor === "owner" || member.role !== "owner");
  const options = assignableRoles(actor);
  const error = roleMut.error ?? removeMut.error;

  return (
    <li className="flex flex-col gap-3 px-5 py-3 sm:flex-row sm:items-center">
      <span aria-hidden className="hidden size-9 shrink-0 place-items-center rounded-full bg-accent/10 text-xs font-semibold text-accent sm:grid">
        {member.full_name
          .split(/\s+/)
          .map((p) => p[0])
          .slice(0, 2)
          .join("")
          .toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">
          {member.full_name}{" "}
          {isSelf && (
            <span className="text-xs font-normal text-muted">(you)</span>
          )}
        </p>
        <p className="truncate text-sm text-muted">{member.email}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {canManage && !isSelf ? (
          <select
            aria-label={`Role for ${member.full_name}`}
            className={`${controlClass} h-8 w-32`}
            value={member.role}
            disabled={roleMut.isPending}
            onChange={(e) => roleMut.mutate(e.target.value as Role)}
          >
            {(options.includes(member.role)
              ? options
              : [member.role, ...options]
            ).map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        ) : (
          <Badge tone={member.role === "owner" ? "ok" : "neutral"}>
            {member.role}
          </Badge>
        )}
        <span className="hidden text-xs text-muted md:inline">
          Joined {dateFmt.format(new Date(member.joined_at))}
        </span>
        {(canManage || isSelf) &&
          (confirming ? (
            <>
              <Button
                size="sm"
                variant="danger"
                onClick={() => removeMut.mutate()}
                disabled={removeMut.isPending}
              >
                {isSelf ? "Leave" : "Remove"}
              </Button>
              <Button size="sm" onClick={() => setConfirming(false)}>Cancel</Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>
              {isSelf ? "Leave…" : "Remove…"}
            </Button>
          ))}
      </div>
      {error && (
        <div className="w-full">
          <ErrorAlert lines={errorLines(error)} />
        </div>
      )}
    </li>
  );
}

function InvitationRow({
  inv,
  canRevoke,
}: {
  inv: Invitation;
  canRevoke: boolean;
}) {
  const queryClient = useQueryClient();
  const revoke = useMutation({
    mutationFn: () => revokeInvitation(inv.id),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["invitations"] }),
  });
  return (
    <li className="flex flex-wrap items-center gap-3 px-5 py-3">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{inv.email}</p>
        <p className="text-sm text-muted">
          {inv.role} ·{" "}
          {inv.status === "expired"
            ? "expired"
            : `expires ${dateFmt.format(new Date(inv.expires_at))}`}
        </p>
      </div>
      <Badge tone={inv.status === "pending" ? "warn" : "neutral"}>
        {inv.status}
      </Badge>
      {canRevoke && (
        <Button size="sm" variant="ghost" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
          Revoke
        </Button>
      )}
    </li>
  );
}

export function TeamPage() {
  const { me, org } = useAuth();
  const actor = org?.role ?? "viewer";
  const isAdmin = atLeast(actor, "admin");
  const members = useQuery({ queryKey: ["members"], queryFn: listMembers });
  const invitations = useQuery({
    queryKey: ["invitations"],
    queryFn: listInvitations,
    enabled: isAdmin,
  });

  return (
    <section aria-labelledby="team-title" className="flex flex-col gap-6">
      <PageHeader
        id="team-title"
        title="Team"
        description={
          <>
            People in {org?.organization_name}. Roles, from least to most access: {ROLES.join(" → ")}.
          </>
        }
      />

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="flex min-w-0 flex-col gap-6">
      <Panel title="Members" icon="team" flush>
        {members.isPending ? (
          <div className="flex flex-col gap-3 p-5">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : members.isError ? (
          <div className="p-5">
            <ErrorAlert lines={errorLines(members.error)} />
          </div>
        ) : (
          <ul className="divide-y divide-line">
            {members.data.items.map((m) => (
              <MemberRow
                key={m.id}
                member={m}
                actor={actor}
                isSelf={m.user_id === me?.user.id}
              />
            ))}
          </ul>
        )}
      </Panel>

      {isAdmin && (
        <Panel title="Pending invitations" flush>
          {invitations.isPending ? (
            <Skeleton className="m-5 h-10" />
          ) : invitations.isError ? (
            <div className="p-5">
              <ErrorAlert lines={errorLines(invitations.error)} />
            </div>
          ) : invitations.data.items.length === 0 ? (
            <p className="px-5 py-4 text-sm text-muted">No pending invitations.</p>
          ) : (
            <ul className="divide-y divide-line">
              {invitations.data.items.map((inv) => (
                <InvitationRow key={inv.id} inv={inv} canRevoke />
              ))}
            </ul>
          )}
        </Panel>
      )}
      </div>

      {isAdmin && (
        <Panel title="Invite someone" icon="plus">
          <InviteForm actor={actor} />
        </Panel>
      )}
      </div>
    </section>
  );
}
