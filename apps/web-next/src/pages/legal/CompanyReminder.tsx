import { useTranslation } from "react-i18next";

import { useAuth } from "../../auth/AuthProvider";
import { Notice } from "../../components/kit";
import { missingDetails } from "./company";

/** Tells the platform admin (nobody else) which company details the public pages still lack. */
export function CompanyReminder({ className }: { className?: string }) {
  const { t } = useTranslation();
  const { me } = useAuth();
  const missing = missingDetails();
  if (!me?.platform_admin || missing.length === 0) return null;
  return (
    <Notice tone="warn" className={className} title={t("admin.companyMissing")} lines={[missing.join(", ")]}>
      <p className="text-muted">{t("admin.companyMissingHow")}</p>
    </Notice>
  );
}
