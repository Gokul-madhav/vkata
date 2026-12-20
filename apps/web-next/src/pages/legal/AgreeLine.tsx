/** "By ... you agree to the terms, privacy policy and refund policy." Links open in a new tab so
 * a half-filled form is kept. */
import type { ReactNode } from "react";
import { Trans } from "react-i18next";

const to = (href: string, children?: ReactNode) => (
  <a href={href} target="_blank" rel="noreferrer" className="font-medium text-accent hover:underline">
    {children}
  </a>
);

export function AgreeLine({ k }: { k: "auth.agree" | "buy.agree" }) {
  return (
    <p className="text-center text-xs text-muted">
      <Trans i18nKey={k} components={{ terms: to("/terms"), privacy: to("/privacy"), refunds: to("/refunds") }} />
    </p>
  );
}
