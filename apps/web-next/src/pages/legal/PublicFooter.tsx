/** Footer of the landing page and every public policy page, with links to all policies. */
import { Link } from "react-router";

import { Wordmark } from "../../components/kit";
import { COMPANY } from "./company";

const LINKS = [
  ["/about", "About us"],
  ["/contact", "Contact us"],
  ["/pricing", "Pricing"],
  ["/terms", "Terms and conditions"],
  ["/privacy", "Privacy policy"],
  ["/refunds", "Cancellation and refunds"],
  ["/delivery", "Shipping and delivery"],
] as const;

export function PublicFooter() {
  return (
    <footer className="border-t border-[var(--lp-line)] px-5 py-10 text-sm text-[var(--lp-muted)]">
      <div className="mx-auto flex max-w-6xl flex-col gap-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Wordmark className="text-base text-white" />
          <p>Made in India for Indian businesses.</p>
        </div>
        <nav aria-label="Company and policies" className="flex flex-wrap gap-x-6 gap-y-3">
          {LINKS.map(([to, label]) => (
            <Link key={to} to={to} className="hover:text-white">
              {label}
            </Link>
          ))}
        </nav>
        {COMPANY.legalName && <p>© 2026 {COMPANY.legalName}</p>}
      </div>
    </footer>
  );
}
