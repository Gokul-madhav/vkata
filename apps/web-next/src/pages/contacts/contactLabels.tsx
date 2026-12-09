import type { TFunction } from "i18next";

import type { ContactSummary } from "../../api/contacts";
import { StatusPill } from "../../components/kit";

/** Suppressed beats status: a suppressed number is never called whatever its status. */
export function contactStatusPill(c: Pick<ContactSummary, "suppressed" | "status">, t: TFunction) {
  return c.suppressed ? (
    <StatusPill tone="bad">{t("contacts.suppressed")}</StatusPill>
  ) : (
    <StatusPill tone={c.status === "active" ? "ok" : "warn"}>{t(`contacts.statuses.${c.status}`)}</StatusPill>
  );
}
