import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { getBilling } from "../../api/billing";
import { ButtonLink, Notice } from "../../components/kit";

/** Is there room for one more agent on this plan? `full` stays false while that is unknown: the
 * api refuses an agent too many anyway. */
// eslint-disable-next-line react-refresh/only-export-components
export function useAgentRoom() {
  const billing = useQuery({ queryKey: ["billing"], queryFn: getBilling, staleTime: 60_000 });
  const room = billing.data?.agents;
  return { asking: billing.isPending, full: room !== undefined && room.used >= room.limit, limit: room?.limit ?? 0 };
}

/** "New agent" on a plan whose agents are all in use. */
export function PlanFull({ limit }: { limit: number }) {
  const { t } = useTranslation();
  return (
    <Notice tone="info" title={t("home.planFull", { count: limit })} lines={[t("home.planFullBody")]}>
      <ButtonLink to="/billing?tab=plans" variant="secondary" className="mt-2">
        {t("billing.seePlans")}
      </ButtonLink>
    </Notice>
  );
}
