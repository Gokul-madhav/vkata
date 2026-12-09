import { Link } from "react-router";

import { PHASES, PHASE_STATUS_LABELS, phaseLabel, type PhaseStatus } from "../app/phases";
import { Badge } from "../components/ui/Badge";
import { Card } from "../components/ui/Card";
import { PageHeader } from "../components/ui/Page";

const TONE: Record<PhaseStatus, "ok" | "warn" | "neutral" | "bad"> = {
  done: "ok",
  awaiting_approval: "warn",
  in_progress: "warn",
  planned: "neutral",
};

export function PhasesPage() {
  return (
    <section aria-labelledby="phases-title" className="flex flex-col gap-6">
      <PageHeader
        id="phases-title"
        title="Test by phase"
        description="Every phase of the build, what it delivers, and where to test it in this app. Screens that are not built yet are still in the menu and say which phase brings them."
      />
      <ol className="grid gap-4 lg:grid-cols-2">
        {PHASES.map((p) => (
          <li key={p.id}>
            <Card className={p.status === "planned" ? "opacity-80" : ""}>
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded-md bg-surface-2 px-2 py-0.5 text-xs font-semibold tabular-nums">
                  {phaseLabel(p.id)}
                </span>
                <h2 className="font-semibold">{p.name}</h2>
                <Badge tone={TONE[p.status]}>{PHASE_STATUS_LABELS[p.status]}</Badge>
              </div>
              <p className="mt-2 text-sm text-muted">{p.summary}</p>
              {p.checks.length > 0 ? (
                <ul className="mt-3 flex flex-col gap-1.5 text-sm">
                  {p.checks.map((c) => (
                    <li key={c.text} className="flex items-start gap-2">
                      <span aria-hidden className="mt-0.5 text-muted">☐</span>
                      <span>
                        {c.text}{" "}
                        {c.to && (
                          <Link to={c.to} className="font-medium whitespace-nowrap text-accent underline">
                            Open →
                          </Link>
                        )}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-sm text-muted italic">Nothing to test yet.</p>
              )}
            </Card>
          </li>
        ))}
      </ol>
    </section>
  );
}
