import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { errorLines } from "../api/client";
import { createOrg } from "../api/orgs";
import { useAuth } from "../auth/AuthProvider";
import { linkClass } from "./auth/AuthShell";
import { AuthShell } from "./auth/AuthShell";
import { ErrorAlert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { TIME_ZONES } from "./settings/timezones";

/** Create an organization: for users with none (e.g. removed from their last one), or an
 * additional one. Compliance steps join this flow in Phase 4. */
export function OnboardingPage() {
  const { org, reload } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      const created = await createOrg(name, timezone);
      await reload(created.id);
      navigate("/", { replace: true });
    } catch (err) {
      setErrors(errorLines(err));
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title={org ? "New organization" : "Create your organization"}
      subtitle={
        org
          ? "You'll be its owner. Switch between organizations from the sidebar."
          : "You're not a member of any organization yet. Create one, or ask an admin to invite you."
      }
      footer={
        org ? (
          <Link to="/" className={linkClass}>
            Cancel
          </Link>
        ) : undefined
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <ErrorAlert lines={errors} />
        <TextField label="Organization name" required value={name} onChange={(e) => setName(e.target.value)} />
        <SelectField label="Time zone" value={timezone} onChange={(e) => setTimezone(e.target.value)} hint="Used for calling windows and reports.">
          {TIME_ZONES.map((tz) => (
            <option key={tz} value={tz}>
              {tz}
            </option>
          ))}
        </SelectField>
        <Button type="submit" variant="primary" disabled={busy || name.trim().length < 2}>
          {busy ? "Creating…" : "Create organization"}
        </Button>
      </form>
    </AuthShell>
  );
}
