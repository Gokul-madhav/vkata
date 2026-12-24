import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { Agent } from "../../api/agents";
import { Notice } from "../../components/kit";
import { dayRange, timeRange } from "../../lib/hours";

/** The agent talks about other opening hours than the calendar it books in. */
export function HoursWarning({ agent, className }: { agent: Agent; className?: string }) {
  const { t } = useTranslation();
  if (!agent.hours_differ?.length) return null;
  const say = (range: string) => (range ? timeRange(range) : t("agent.hours.closed"));
  return (
    <Notice
      tone="warn"
      className={className}
      title={t("agent.hours.title")}
      lines={[
        ...agent.hours_differ.map((d) => t("agent.hours.line", { days: dayRange(d.days), agent: say(d.agent), calendar: say(d.calendar) })),
        t("agent.hours.why"),
      ]}
    >
      <Link to="/calendar?hours=1" className="font-medium underline">
        {t("agent.hours.open")}
      </Link>
    </Notice>
  );
}
