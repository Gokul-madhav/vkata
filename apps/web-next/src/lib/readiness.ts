import type { ComplianceProfile, ComplianceReference, PhoneNumber } from "../api/compliance";

/** What still stops calls, in the same order as the api's own gate (compliance/gate.py,
 * `_org_reasons` and `_number_reasons`). For showing only: the gate decides on every call. */

export type NumberProblem = "off" | "undeclared" | "header" | "headerRejected" | "confirm" | "confirmRejected" | "bfsi" | "landline" | "series";
export type Step = "kyc" | "a2p" | "dlt" | "number";

const DLT_SERIES = new Set<PhoneNumber["series"]>(["140", "1600", "1601"]);
export const needsDlt = (n: PhoneNumber) => DLT_SERIES.has(n.series);

export function numberProblems(n: PhoneNumber, p: ComplianceProfile, r?: ComplianceReference): NumberProblem[] {
  const out: NumberProblem[] = [];
  if (n.status !== "active") out.push("off");
  if (!n.a2p_declared) out.push("undeclared");
  if (n.series === "other") out.push("series");
  if (n.series === "1600" && !p.is_bfsi) out.push("bfsi");
  if (n.series === "landline" && r && !r.allow_landline_commercial) out.push("landline");
  if (needsDlt(n) && n.dlt_header_status !== "approved") out.push(n.dlt_header_status === "rejected" ? "headerRejected" : "header");
  if (n.series === "landline" && n.dlt_header_status === "pending") out.push("confirm");
  if (n.series === "landline" && n.dlt_header_status === "rejected") out.push("confirmRejected");
  return out;
}

/** Steps left before this business can make a call from at least one of its numbers. */
export function stepsLeft(p: ComplianceProfile, numbers: PhoneNumber[], r?: ComplianceReference): Step[] {
  const left: Step[] = [];
  if (p.kyc_status !== "approved") left.push("kyc");
  if (p.a2p_declaration_status !== "confirmed") left.push("a2p");
  const usable = numbers.filter((n) => numberProblems(n, p, r).length === 0);
  const dltOnly = (list: PhoneNumber[]) => list.length > 0 && list.every(needsDlt);
  if (!p.dlt_pe_id && dltOnly(usable.length ? usable : numbers)) left.push("dlt");
  if (usable.length === 0) left.push("number");
  return left;
}
