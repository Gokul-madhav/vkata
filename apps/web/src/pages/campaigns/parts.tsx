import { CAMPAIGN_STATUS_LABELS, type CampaignStatus, type Progress } from "../../api/campaigns";
import { Badge } from "../../components/ui/Badge";

const STATUS_TONES: Record<CampaignStatus, "ok" | "bad" | "warn" | "neutral"> = {
  draft: "neutral",
  scheduled: "warn",
  running: "ok",
  paused: "warn",
  stopping: "warn",
  stopped: "bad",
  completed: "ok",
};

export function StatusBadge({ status }: { status: CampaignStatus }) {
  return <Badge tone={STATUS_TONES[status]}>{CAMPAIGN_STATUS_LABELS[status]}</Badge>;
}

/** Finished (done + blocked + cancelled) out of all jobs. */
export function ProgressBar({ progress }: { progress: Progress }) {
  const finished = progress.done + progress.blocked + progress.cancelled;
  const pct = progress.total ? Math.round((finished / progress.total) * 100) : 0;
  return (
    <div>
      <div
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="Campaign progress"
        className="h-2 overflow-hidden rounded-full bg-surface-2"
      >
        <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-xs text-muted">
        {finished} of {progress.total} contacts finished
        {progress.calls_in_flight > 0 ? ` · ${progress.calls_in_flight} on a call now` : ""}
      </p>
    </div>
  );
}
