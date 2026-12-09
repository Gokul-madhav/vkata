import { useTranslation } from "react-i18next";

import { ButtonLink } from "../components/kit";

export function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <div className="py-16 text-center">
      <h1 className="font-display text-2xl font-semibold">{t("notFound.title")}</h1>
      <ButtonLink to="/" variant="secondary" className="mt-6">
        {t("notFound.back")}
      </ButtonLink>
    </div>
  );
}
