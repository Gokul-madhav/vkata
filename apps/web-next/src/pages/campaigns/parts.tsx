import { useTranslation } from "react-i18next";

import type { CampaignStatus, Progress } from "../../api/campaigns";
import { StatusPill, type Tone } from "../../components/kit";

const TONES: Record<CampaignStatus, Tone> = {
  draft: "neutral",
  scheduled: "warn",
  running: "hot",
  paused: "warn",
  stopping: "warn",
  stopped: "bad",
  completed: "neutral", // only finished: the results say whether it went well
};

export function CampaignStatusPill({ status }: { status: CampaignStatus }) {
  const { t } = useTranslation();
  return <StatusPill tone={TONES[status]}>{t(`campaigns.statuses.${status}`)}</StatusPill>;
}

/** Finished (done + blocked + cancelled) out of all jobs. */
export function ProgressBar({ progress }: { progress: Progress }) {
  const { t } = useTranslation();
  const finished = progress.done + progress.blocked + progress.cancelled;
  const pct = progress.total ? Math.round((finished / progress.total) * 100) : 0;
  return (
    <div>
      <div
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={t("campaigns.progress")}
        className="h-2 overflow-hidden rounded-full bg-surface-2"
      >
        <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-xs text-muted">
        {t("campaigns.finishedOf", { finished, total: progress.total })}
        {progress.calls_in_flight > 0 ? ` · ${t("campaigns.onCallNow", { count: progress.calls_in_flight })}` : ""}
      </p>
    </div>
  );
}
