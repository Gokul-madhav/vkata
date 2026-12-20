/** The business behind Vakta, as printed on every public policy page. Fill in every empty value
 * with the same details as the PAN / GST / Udyam papers given to Razorpay: an empty one shows as
 * an amber "to be added" mark on the pages. */
export const COMPANY = {
  /** Exactly as on the PAN or registration certificate. */
  legalName: "",
  /** Full postal address with PIN code (not a PO box). */
  address: "",
  phone: "",
  email: "",
  hours: "Monday to Friday, 10 am to 6 pm (IST)",
  /** The named person who handles complaints, and their job title. */
  grievanceName: "",
  grievanceTitle: "Grievance Officer",
  /** City whose courts handle disputes. */
  courtCity: "",
  /** Optional: shown on the contact page only when filled in. */
  gstin: "",
};

export const UPDATED = "20 December 2026";

/** What the amber mark says for an empty value. */
export const MISSING: Record<string, string> = {
  legalName: "legal business name",
  address: "business address",
  phone: "phone number",
  email: "support email",
  grievanceName: "name of grievance officer",
  courtCity: "city",
};
