import { Link } from "react-router";

import { phase, phaseLabel, PHASE_STATUS_LABELS } from "../app/phases";
import { Badge } from "./ui/Badge";
import { Card } from "./ui/Card";

/** Inline notice for a part of a page that a later phase builds. */
export function PhaseNotice({ phaseId, feature }: { phaseId: string; feature: string }) {
  const p = phase(phaseId);
  return (
    <div className="rounded-lg border border-dashed border-line bg-surface-2/50 px-4 py-3 text-sm">
      <p>
        <Badge tone="neutral">{phaseLabel(phaseId)}</Badge>{" "}
        <span className="font-medium">{feature}</span> is not built yet. It arrives in{" "}
        <Link to="/phases" className="font-medium underline">
          {phaseLabel(phaseId)}: {p.name}
        </Link>{" "}
        ({PHASE_STATUS_LABELS[p.status].toLowerCase()}).
      </p>
    </div>
  );
}

/** Whole page for a screen that a later phase builds. */
export function ComingSoonPage({
  title,
  phaseId,
  planned,
}: {
  title: string;
  phaseId: string;
  planned: string[];
}) {
  const p = phase(phaseId);
  return (
    <section aria-labelledby="soon-title" className="flex flex-col gap-6">
      <div>
        <h1 id="soon-title" className="text-2xl font-semibold tracking-tight">
          {title}
        </h1>
        <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
          <Badge tone="warn">Not built yet</Badge>
          Arrives in <strong className="text-ink">{phaseLabel(phaseId)}: {p.name}</strong>
          <span>· {PHASE_STATUS_LABELS[p.status]}</span>
        </p>
      </div>
      <Card>
        <h2 className="font-semibold">What this page will do</h2>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-muted">
          {planned.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
        <p className="mt-4 text-sm">
          Nothing to test here yet. See{" "}
          <Link to="/phases" className="font-medium underline">
            Test by phase
          </Link>{" "}
          for what you can test today.
        </p>
      </Card>
    </section>
  );
}
