import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { getCall, type CallListItem } from "../../api/calls";
import { Notice } from "../../components/kit";
import { failureCode, readableReason, type CallProblemInput } from "../../lib/callFailure";

/** Compliance reasons that are settled on one screen, with the link that fixes them. */
const FIX: Record<string, string> = {
  kyc_not_approved: "/settings/compliance",
  a2p_not_declared: "/settings/compliance",
  dlt_entity_missing: "/settings/compliance",
  number_missing: "/settings/compliance",
  number_inactive: "/settings/compliance",
  number_not_in_a2p_declaration: "/settings/compliance",
  series_not_allowed: "/settings/compliance",
  series_requires_bfsi: "/settings/compliance",
  landline_commercial_disabled: "/settings/compliance",
  dlt_header_not_approved: "/settings/compliance",
  number_not_confirmed: "/settings/compliance",
};

export function useBlockedLabel(): (code: string) => string {
  const { t } = useTranslation();
  return (code) => t(`callFailure.blocked.${code}`, { defaultValue: t("callFailure.blocked.other") });
}

/** On the call itself: what went wrong and what to do about it. Nothing when the call was fine. */
export function CallProblem({ call }: { call: CallProblemInput & { blocked_reasons?: string[] } }) {
  const { t } = useTranslation();
  const blockedLabel = useBlockedLabel();
  if (call.status === "blocked_compliance") {
    const reasons = call.blocked_reasons ?? [];
    const fix = reasons.map((r) => FIX[r]).find(Boolean);
    return (
      <Notice tone="bad" title={t("callFailure.blockedTitle")} lines={reasons.map(blockedLabel)}>
        {fix && (
          <Link to={fix} className="font-medium text-accent hover:underline">
            {t("callFailure.fixCompliance")}
          </Link>
        )}
      </Notice>
    );
  }
  const code = failureCode(call);
  if (!code) return null;
  const quiet = code === "noAnswer" || code === "busy";
  const said = readableReason(typeof call.error?.message === "string" ? call.error.message : call.reason);
  return (
    <Notice tone={quiet ? "warn" : "bad"} title={code === "unknown" && said ? said : t(`callFailure.${code}.what`)}>
      <p>{t(`callFailure.${code}.todo`)}</p>
      {!quiet && call.hangup_cause && <p className="mt-1 text-xs text-muted">{t("callFailure.said", { cause: call.hangup_cause })}</p>}
    </Notice>
  );
}

/** One line for the calls list. The list has no hang-up cause unless the api sends it, so a
 * failed call without a reason asks for its details once (the same cache the call page uses). */
export function FailedLine({ call }: { call: Pick<CallListItem, "id" | "status" | "reason" | "hangup_cause"> }) {
  const { t } = useTranslation();
  const known = Boolean(call.reason) || call.hangup_cause !== undefined;
  const detail = useQuery({ queryKey: ["calls", "detail", call.id], queryFn: () => getCall(call.id), enabled: !known, staleTime: Infinity });
  const c = known ? call : (detail.data ?? call);
  const said = readableReason(call.reason);
  if (said) return <>{said}</>;
  return <>{t(`callFailure.${failureCode(c) ?? "unknown"}.what`)}</>;
}
