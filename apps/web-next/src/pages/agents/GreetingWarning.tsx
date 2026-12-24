import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Notice } from "../../components/kit";
import { greetingMismatch } from "../../lib/greeting";

/** The agent opens in one language and its greeting is written in another. `children`: a way out. */
export function GreetingWarning({
  greeting,
  language,
  className,
  children,
}: {
  greeting: string;
  language: string | undefined;
  className?: string;
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  if (!greetingMismatch(greeting, language)) return null;
  const lang = t(`languages.${language}`, { defaultValue: language });
  return (
    <Notice tone="warn" className={className} title={t("agent.f.greetingOther", { lang })} lines={[t("agent.f.greetingOtherBody", { lang })]}>
      {children}
    </Notice>
  );
}
