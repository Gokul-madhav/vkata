import { ArrowLeft } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { PageHeader } from "../../components/kit";
import { dateTime } from "../../lib/format";
import { callWho } from "../../lib/labels";
import { CallDetailView, useCall } from "./CallDetail";

/** One call on its own page (shareable link); the list opens the same view in a drawer. */
export function CallPage() {
  const { t } = useTranslation();
  const { callId = "" } = useParams();
  const call = useCall(callId);
  const c = call.data;
  return (
    <>
      <Link to="/calls" className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-muted hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden />
        {t("calls.title")}
      </Link>
      <PageHeader
        title={c ? t(c.direction === "inbound" ? "call.titleIn" : "call.title", { to: callWho(c, t) }) : t("calls.drawerTitle")}
        subtitle={
          c
            ? [c.campaign ? c.campaign.name : t("call.testCall"), c.agent ? `${c.agent.name} v${c.agent.version_no}` : null, dateTime(c.queued_at)]
                .filter(Boolean)
                .join(" · ")
            : undefined
        }
      />
      <CallDetailView callId={callId} />
    </>
  );
}
