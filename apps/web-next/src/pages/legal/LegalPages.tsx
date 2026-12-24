/** Public company and policy pages (no login): the ones Razorpay checks before it switches on
 * live payments. Text is in content.ts, business details in company.ts. */
import { useEffect, type ReactNode } from "react";
import { Link } from "react-router";

import { Wordmark } from "../../components/kit";
import { CREDITS_RULE, NUMBER_RULE, PACKS } from "../landing/copy";
import { INBOUND_ADDON, PLANS } from "../landing/details";
import "../landing/landing.css";
import { COMPANY, UPDATED } from "./company";
import { ABOUT, CONTACT_PAGE, DELIVERY, PRICING, PRIVACY, REFUNDS, TERMS, type Block, type Doc, type Line } from "./content";
import { CompanyReminder } from "./CompanyReminder";
import { PublicFooter } from "./PublicFooter";

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;
const linkClass = "text-[var(--lp-warm)] underline underline-offset-2 hover:text-white";

function Value({ k }: { k: string }) {
  const value = (COMPANY as Record<string, string>)[k];
  if (!value) return null; // lineText() leaves such lines out
  if (k === "email") return <a className={linkClass} href={`mailto:${value}`}>{value}</a>;
  if (k === "phone") return <a className={linkClass} href={`tel:${value.replace(/[^\d+]/g, "")}`}>{value}</a>;
  return value;
}

/** The text of a line, or null when it needs a company detail that is not filled in yet. */
function lineText(line: Line): string | null {
  const versions = typeof line === "string" ? [line] : line.any;
  const filled = (v: string) => [...v.matchAll(/\{(\w+)\}/g)].every((m) => (COMPANY as Record<string, string>)[m[1] ?? ""]);
  return versions.find(filled) ?? null;
}

/** Prints `{key}` company values and `[[/path|words]]` links. */
function Rich({ text }: { text: string }) {
  return text.split(/(\{\w+\}|\[\[[^\]]+\]\])/).map((part, i): ReactNode => {
    if (part.startsWith("{")) return <Value key={i} k={part.slice(1, -1)} />;
    if (part.startsWith("[[")) {
      const [to = "", words] = part.slice(2, -2).split("|");
      return <Link key={i} to={to} className={linkClass}>{words}</Link>;
    }
    return part;
  });
}

const isList = (b: Block): b is readonly Line[] => Array.isArray(b);

function BlockView({ block }: { block: Block }) {
  if (!isList(block)) {
    const text = lineText(block);
    return text && <p><Rich text={text} /></p>;
  }
  return (
    <ul className="list-disc space-y-2 pl-5">
      {block.map(lineText).map((text) => text && <li key={text}><Rich text={text} /></li>)}
    </ul>
  );
}

function DocPage({ doc, children }: { doc: Doc; children?: ReactNode }) {
  useEffect(() => {
    document.title = `${doc.title} · Vakta`;
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [doc]);
  return (
    <div className="lp flex min-h-screen flex-col">
      <header className="border-b border-[var(--lp-line)]">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
          <Link to="/welcome" className="text-xl" aria-label="Vakta home">
            <Wordmark className="text-white" />
          </Link>
          <Link to="/login" className="text-sm text-[var(--lp-muted)] hover:text-white">Sign in</Link>
        </div>
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 px-5 py-14">
        <h1 className="text-4xl font-bold tracking-tight">{doc.title}</h1>
        <p className="mt-4 text-lg text-[var(--lp-muted)]">{lineText(doc.intro)}</p>
        {doc.policy && <p className="mt-2 text-sm text-[var(--lp-muted)]">Last updated: {UPDATED}</p>}
        {children}
        <CompanyReminder className="mt-6" />
        {doc.sections.filter((s) => s.body.some((b) => isList(b) || lineText(b))).map((s) => (
          <section key={s.title} className="mt-10 space-y-3 leading-relaxed">
            <h2 className="text-xl font-semibold">{s.title}</h2>
            {s.body.map((b, i) => (
              <BlockView key={i} block={b} />
            ))}
          </section>
        ))}
        {doc.path === "/contact" && COMPANY.gstin && <p className="mt-10">GSTIN: {COMPANY.gstin}</p>}
      </main>
      <PublicFooter />
    </div>
  );
}

function PriceTable({ title, head, rows }: { title: string; head: string[]; rows: string[][] }) {
  return (
    <section className="mt-10">
      <h2 className="text-xl font-semibold">{title}</h2>
      <div className="lp-card mt-3 overflow-x-auto">
        <table className="w-full text-left">
          <thead className="text-sm text-[var(--lp-muted)]">
            <tr>{head.map((h) => <th key={h} scope="col" className="px-4 py-3 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r[0]} className="border-t border-[var(--lp-line)]">
                {r.map((c, i) => <td key={head[i]} className="px-4 py-3">{c}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function PricingPage() {
  return (
    <DocPage doc={PRICING}>
      <PriceTable
        title="Monthly plans"
        head={["Plan", "Price a month", "Minutes a month", "Calls at once", "Agents", "Team members"]}
        rows={PLANS.map((p) => [p.name, p.rupees ? inr(p.rupees) : "Free", p.minutes.toLocaleString("en-IN"), String(p.calls), String(p.agents), String(p.seats)])}
      />
      <PriceTable
        title="Credit packs"
        head={["Pack", "Price", "Per minute"]}
        rows={PACKS.map((p) => [`${p.credits.toLocaleString("en-IN")} credits`, inr(p.rupees), `₹${(p.rupees / p.credits).toFixed(2)}`])}
      />
      <PriceTable
        title="Add-on"
        head={["Add-on", "Price", "Lasts"]}
        rows={[["Incoming calls", inr(INBOUND_ADDON.rupees), `${INBOUND_ADDON.days} days`]]}
      />
      <section className="mt-10">
        <h2 className="text-xl font-semibold">Your calling number</h2>
        <p className="mt-3 text-[var(--lp-muted)]">
          {NUMBER_RULE}{" "}
          <Link to="/contact" className="underline">
            Contact us
          </Link>
        </p>
      </section>
      <section className="mt-10">
        <h2 className="text-xl font-semibold">What uses credits</h2>
        <p className="mt-3 text-[var(--lp-muted)]">{CREDITS_RULE}</p>
      </section>
    </DocPage>
  );
}

export const AboutPage = () => <DocPage doc={ABOUT} />;
export const ContactUsPage = () => <DocPage doc={CONTACT_PAGE} />;
export const TermsPage = () => <DocPage doc={TERMS} />;
export const PrivacyPage = () => <DocPage doc={PRIVACY} />;
export const RefundsPage = () => <DocPage doc={REFUNDS} />;
export const DeliveryPage = () => <DocPage doc={DELIVERY} />;
