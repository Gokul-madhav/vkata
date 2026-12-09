import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { atLeast } from "../../api/auth";
import { errorLines } from "../../api/client";
import { getCurrentOrg, updateCurrentOrg, type Org } from "../../api/orgs";
import { useAuth } from "../../auth/AuthProvider";
import { Button, Card, DetailList, ErrorState, Field, Input, LoadingBlock, Notice, PageHeader, Select } from "../../components/kit";
import { TIME_ZONES } from "../../lib/timezones";

function OrgForm({ org, canEdit }: { org: Org; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { reload } = useAuth();
  const [name, setName] = useState(org.name);
  const [timezone, setTimezone] = useState(org.timezone);
  const save = useMutation({
    mutationFn: () => updateCurrentOrg({ name, timezone }),
    onSuccess: async (updated) => {
      qc.setQueryData(["org"], updated);
      await reload(); // the sidebar shows the org name
    },
  });
  const dirty = name.trim() !== org.name || timezone !== org.timezone;
  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {!canEdit && <Notice tone="info" lines={[t("org.adminOnly")]} />}
      <Field label={t("org.name")}>{(p) => <Input {...p} value={name} disabled={!canEdit} required onChange={(e) => setName(e.target.value)} />}</Field>
      <Field label={t("campaignForm.timezone")} hint={t("org.timezoneHint")}>
        {(p) => (
          <Select {...p} value={timezone} disabled={!canEdit} onChange={(e) => setTimezone(e.target.value)}>
            {(TIME_ZONES.includes(timezone) ? TIME_ZONES : [timezone, ...TIME_ZONES]).map((tz) => (
              <option key={tz} value={tz}>
                {tz}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <DetailList
        columns={3}
        items={[
          { label: t("org.slug"), value: <span className="font-mono text-xs">{org.slug}</span> },
          { label: t("org.recordingsKept"), value: t("org.days", { count: org.recording_retention_days }) },
          { label: t("org.transcriptsKept"), value: t("org.days", { count: org.transcript_retention_days }) },
        ]}
      />
      <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
      {save.isSuccess && !dirty && <Notice tone="ok" lines={[t("org.saved")]} />}
      {canEdit && (
        <div className="flex justify-end border-t border-line pt-4">
          <Button type="submit" disabled={!dirty || save.isPending || name.trim().length < 2}>
            {save.isPending ? t("common.saving") : t("org.save")}
          </Button>
        </div>
      )}
    </form>
  );
}

export function OrgSettingsPage() {
  const { t } = useTranslation();
  const { org: membership } = useAuth();
  const org = useQuery({ queryKey: ["org"], queryFn: getCurrentOrg });
  const canEdit = membership ? atLeast(membership.role, "admin") : false;
  return (
    <>
      <PageHeader title={t("org.title")} subtitle={t("org.subtitle")} />
      <Card title={t("org.general")} className="max-w-2xl">
        {org.isPending ? (
          <LoadingBlock rows={2} />
        ) : org.isError ? (
          <ErrorState error={org.error} onRetry={() => void org.refetch()} />
        ) : (
          <OrgForm key={org.data.id} org={org.data} canEdit={canEdit} />
        )}
      </Card>
    </>
  );
}
