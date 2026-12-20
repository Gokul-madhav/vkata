/** Platform admin: how many agents one business may have, above or below its plan's limit. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { setAgentLimit, type AdminOrg } from "../../api/admin";
import { errorLines } from "../../api/client";
import { Button, Card, Field, Input, Notice } from "../../components/kit";

export function AgentLimit({ org }: { org: AdminOrg }) {
  const qc = useQueryClient();
  const [value, setValue] = useState(String(org.agents_limit));
  const save = useMutation({
    mutationFn: (limit: number | null) => setAgentLimit(org.id, limit),
    onSuccess: () => qc.invalidateQueries(),
  });
  return (
    <Card title="Agent limit">
      <p className="mb-3 text-sm">
        Has {org.agents}, may have {org.agents_limit}. {org.agents_limit_own === null ? "This is the plan's limit." : "Set for this business."}
      </p>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(Number(value));
        }}
      >
        <Field label="Agents allowed">
          {(props) => <Input {...props} type="number" min={0} max={10000} required value={value} onChange={(e) => setValue(e.target.value)} />}
        </Field>
        <Button type="submit" variant="secondary" disabled={save.isPending || value === "" || Number(value) === org.agents_limit}>
          Save limit
        </Button>
        {org.agents_limit_own !== null && (
          <Button type="button" variant="ghost" disabled={save.isPending} onClick={() => save.mutate(null)}>
            Use the plan's limit
          </Button>
        )}
      </form>
      <p className="mt-2 text-xs text-muted">A lower limit doesn't delete agents. The business just can't add more.</p>
      {save.isError && <Notice tone="bad" className="mt-3" lines={errorLines(save.error)} />}
    </Card>
  );
}
