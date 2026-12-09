import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { getCurrentOrg, updateCurrentOrg, type Org } from "../../api/orgs";
import { useAuth } from "../../auth/AuthProvider";
import { Alert, ErrorAlert } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Card";
import { DetailList, PageHeader, Panel } from "../../components/ui/Page";
import { SelectField, TextField } from "../../components/ui/Field";
import { TIME_ZONES } from "./timezones";

function OrgForm({ org, canEdit }: { org: Org; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const { reload } = useAuth();
  const [name, setName] = useState(org.name);
  const [timezone, setTimezone] = useState(org.timezone);
  const save = useMutation({
    mutationFn: () => updateCurrentOrg({ name, timezone }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(["org"], updated);
      await reload(); // the sidebar shows the org name
    },
  });
  const dirty = name.trim() !== org.name || timezone !== org.timezone;

  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate();
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      {!canEdit && <Alert tone="info">Only admins and owners can change these settings.</Alert>}
      <TextField label="Name" value={name} disabled={!canEdit} required onChange={(e) => setName(e.target.value)} />
      <SelectField
        label="Time zone"
        value={timezone}
        disabled={!canEdit}
        onChange={(e) => setTimezone(e.target.value)}
        hint="Used for calling windows and reports."
      >
        {(TIME_ZONES.includes(timezone) ? TIME_ZONES : [timezone, ...TIME_ZONES]).map((tz) => (
          <option key={tz} value={tz}>
            {tz}
          </option>
        ))}
      </SelectField>
      <DetailList
        columns={3}
        items={[
          { label: "Slug", value: <span className="font-mono text-xs">{org.slug}</span> },
          { label: "Recordings kept", value: `${org.recording_retention_days} days` },
          { label: "Transcripts kept", value: `${org.transcript_retention_days} days` },
        ]}
      />
      {save.isError && <ErrorAlert lines={errorLines(save.error)} />}
      {save.isSuccess && !dirty && <Alert tone="ok">Saved.</Alert>}
      {canEdit && (
        <div className="flex justify-end border-t border-line pt-4">
          <Button type="submit" variant="primary" disabled={!dirty || save.isPending || name.trim().length < 2}>
            {save.isPending ? "Saving…" : "Save changes"}
          </Button>
        </div>
      )}
    </form>
  );
}

export function OrgSettingsPage() {
  const { org: membership } = useAuth();
  const org = useQuery({ queryKey: ["org"], queryFn: getCurrentOrg });
  const canEdit = membership ? atLeast(membership.role, "admin") : false;

  return (
    <section aria-labelledby="org-title" className="flex flex-col gap-6">
      <PageHeader id="org-title" title="Organization" description="Your organization's name, time zone and data retention." />
      <Panel title="General" icon="building" className="max-w-2xl">
        {org.isPending ? (
          <div className="flex max-w-md flex-col gap-3">
            <Skeleton className="h-9" />
            <Skeleton className="h-9" />
          </div>
        ) : org.isError ? (
          <ErrorAlert lines={errorLines(org.error)} />
        ) : (
          // key: reset the form when switching orgs
          <OrgForm key={org.data.id} org={org.data} canEdit={canEdit} />
        )}
      </Panel>
    </section>
  );
}
