# India compliance checklist

Status: reviewed for the release gate, 2026-12-23. **Every line still needs a lawyer's review before real campaigns.** Status values: `pending` → `implemented` → `verified` (tested) → `legal-reviewed`. Nothing is `legal-reviewed` yet.

> This document is engineering guidance, **not legal advice**. All rules must be reviewed by Indian telecom/privacy counsel before production campaigns are enabled (decision D10). Sources and confidence are in [decisions/0000](decisions/0000-phase0-verification-log.md) and [decisions/0007](decisions/0007-contacts-compliance-campaigns.md).

## TRAI TCCCPR (Third Amendment) Regulations, 2026: what the text says

Read on 2026-11-29 from the gazette text: TRAI notification No. RG-25/(25)/2023-QoS, 18 September 2026, regulation **05 of 2026**, amending TCCCPR 2018 (`trai.gov.in/sites/default/files/2026-09/Regulation_18092026.pdf`, 59 pages including the explanatory memorandum). Clause numbers below are from that text. **Commencement:** most changes take effect 30 days after publication (about 18 Oct 2026). Amendment regulations 4, 6, 8(a) and 18 take effect after 60 days (about 17 Nov 2026), so the **A2P declaration and A2P termination charge are already in force**. The appeal and complaint-corroboration changes take effect after 90 days (about 17 Dec 2026).

1. **AI calls are "A2P calls"** (new clause 2(ea)): "a voice call that is initiated by an application, software system, or automated platform without direct human dialling … including using autodialling, robo-calls and/or pre-recorded/artificial voice technologies". TRAI rejected requests to exclude AI-enabled or agent-assisted calls (memorandum §5 D). Every call this platform places is an A2P call.
2. **Mandatory A2P declaration** (principal regulation 4, substituted). "Every Sender shall declare to the Originating Access Provider (OAP), in advance, about the use of A2P calls, along with … CLI ranges to be used", recorded by the OAP on the DLT platform. **Any A2P call without prior declaration is treated as UCC** and the OAP acts against the Sender. → The gate requires the org's declaration to be confirmed **and** the calling number to be declared.
3. **Number series** (memorandum §5 D xii, §6 B):
   - 140xx: promotional calls.
   - 1600xx: service and transactional calls, for BFSI and government only.
   - **1601xx (new):** service and transactional calls for other sectors. It is being phased in; the first phase (TRAI Direction, 10 Aug 2026) covers utilities, logistics and courier only.
   - Calls from 140xx, 1600xx and 1601xx are never AI-flagged as spam (21A(1) proviso) and are exempt from the new A2P termination charge (35A).
   - The text says commercial calls must use registered headers or the designated series. Whether non-BFSI sectors outside the 1601 phase (for example real estate) may still use landlines for **service** calls is **not answered** by this text, so it is a legal-review item.
4. **Termination charge** (35A): the terminating operator may charge up to ₹0.05/min for A2P calls that are **not** from a designated series. This is a cost item for billing (Phase 9).
5. **Consent**:
   - It may be "explicit or inferred" (2(k)). TCCCPR consent is separate from DPDP consent, and revoking it only stops commercial voice and SMS, not other processing (Explanations 1–3).
   - **Explicit consent** must be verified by, or **registered in, the DLT Consent Register**. Consent taken outside DLT counts only once it is "subsequently registered in the Consent Register" (2(y)).
   - Service calls that facilitate an ongoing purchase need explicit consent, **valid 7 days**, renewable by the customer (2(bh)(ii)).
   - Service calls about a product the customer already bought (warranty, delivery, recalls, OTPs and similar) need no explicit consent (2(bh)(i)).
6. **"Relationship"** (2(bb)) includes an enquiry the recipient submitted in writing or digitally **within the 7 days** before the call, provided the Sender keeps it in a verifiable form, and an application made within the last 3 months. This is relevant to website-enquiry callbacks. **Whether a relationship counts as inferred consent for promotional calls is a legal-review item**, so the platform does not rely on it.
7. **Customer preferences** (Schedule-II, substituted): BLOCK PROMO (code 50) blocks all promotional calls. There are 8 content categories (1 banking/insurance/financial, **2 real estate**, 3 education, 4 health, 5 consumer goods/automobiles, 6 communication/broadcasting/entertainment/IT, 7 tourism/leisure, 8 food/beverages). Existing FULLY BLOCK preferences migrate to BLOCK PROMO. Transactional and service calls are never blocked by these preferences. Scrubbing against preferences and consent is the OAP's job: the OAP pays ₹1,000 per valid complaint if its scrubbing fails (27(1)(a)). The Sender has no direct preference lookup in this text.
8. **Complaints and penalties** (principal 25, substituted, and 21A):
   - A complaint is valid only if made within 7 days of the call.
   - Unregistered senders: 3+ complaints from unique recipients in 10 days together with an AI-flagged CLI, **or** 5+ complaints in 10 days, means immediate suspension and an investigation.
   - A first violation bars **all** the sender's telecom resources for 15 days. Later violations mean disconnection for 1 year plus blacklisting.
   - Five AI-flagged CLIs in 10 days trigger KYC re-verification, then physical verification, then the same bars.
   - Restoration costs ₹5,000 per resource, capped at ₹5 lakh (29).
9. **Not in this amendment:** a time-of-day calling window. Customers can set time-band and day preferences (Schedule-II), and the OAP scrubs those. The platform window therefore stays a configurable, conservative default.

## Checklist

### A. Eligibility and KYC
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| A1 | Platform owner is an India-registered business, KYC-approved on Plivo, India data-region org | Ops prerequisite | pending |
| A2 | Each tenant is India-registered. KYC document: GST cert, CIN, or Udyam (PAN alone is not accepted) | `org_compliance_profiles.kyc_status` must be `approved` before any campaign starts or call is dialled | verified (tests) |
| A3 | Reseller model: a separate Plivo KYC application per tenant customer | Tracked per org; see risks R3 (sub-accounts) | pending |
| A4 | BFSI/government flag for 1600-series | `is_bfsi` / `bfsi_regulator` required to use a 1600 number | verified (tests) |

### B. A2P / AI voice
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| B1 | AI calls are A2P calls (TCCCPR 2(ea), verified in gazette text) | All calls treated as A2P | implemented |
| B2 | A2P declaration to the OAP with the CLI ranges, recorded on DLT (principal reg. 4, in force about 17 Nov 2026) | Gate requires `a2p_declaration_status=confirmed` **and** `phone_numbers.a2p_declared=true` for the calling number | verified (tests) |
| B3 | Read the TCCCPR 3rd Amendment 2026 | Done 2026-11-29 (summary above) | verified |

### C. Number series by call category
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| C1 | 140xx → promotional only | Series `140` allows `{promotional}` | verified (tests) |
| C2 | 1600xx → service/transactional, BFSI and government only | Series `1600` allows `{service, transactional}` and needs org `is_bfsi` | verified (tests) |
| C3 | 1601xx → service/transactional, non-BFSI sectors (phased) | Series `1601` allows `{service, transactional}` | verified (tests) |
| C4 | Landline (080/022…) → service/transactional only; never promotional. **Legal question:** still permitted for non-1601 sectors? | Series `landline` allows `{service, transactional}`; platform switch `ALLOW_LANDLINE_COMMERCIAL` (on by default for local testing) | implemented, legal review |
| C5 | Mobile / other 10-digit numbers → never for commercial A2P calls | Series `other` allows nothing | verified (tests) |
| C6 | Wrong series = UCC regardless of consent | Gate checks the category is in the series' allowed set at start and at every dial | verified (tests) |
| C7 | 140/1600/1601 header provisioning on DLT | `phone_numbers.dlt_header_status = approved` and org `dlt_pe_id` required | implemented |

### D. DLT
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| D1 | PE registration on Tata DLT; PE ID stored | `dlt_pe_id` required for 140/1600/1601 | implemented |
| D2 | TM registration (Mumbai/Karnataka for 140/160); Aggregator Telemarketer Declaration | `dlt_tm_id` stored | implemented (stored only) |
| D3 | Voice header + template per type | Tracked on the phone number (`dlt_header_status`) | implemented |

### E. Consent
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| E1 | Explicit, documented, purpose-specific consent before commercial calls | `contact_consent_records` with purpose, channel=voice, source, captured_at, evidence_ref | verified (tests) |
| E2 | Explicit consent registered in the DLT Consent Register (2(y)) | `dlt_registered` + `dlt_consent_ref` on the record; required for promotional while `REQUIRE_DLT_CONSENT_REGISTRATION=true` (default) | verified (tests) |
| E3 | Validity per purpose: service-ongoing **7 days** (2(bh)(ii), verified); promotional platform default 180 days (D6, pending legal); transactional 30 minutes | `expires_at` set at capture from config; gate rejects expired | verified (tests) |
| E4 | Revocable at any time | Revoke endpoint; opt-out revokes every voice consent for the number | verified (tests) |
| E5 | Evidence retrievable within 5 business days | `evidence_ref` + contact timeline | implemented (export in Phase 8) |
| E6 | Service calls about a product already bought need no explicit consent (2(bh)(i)); "relationship" enquiries (2(bb)) | **Not used.** The gate requires a consent record for every category until legal review | pending |

### F. DND, opt-out, complaints
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| F1 | Honour customer preferences for promotional calls (BLOCK PROMO and content categories) | `DndChecker` interface. Promotional campaigns carry a TRAI content category. **No sender-side lookup exists in the text and none is integrated → promotional dials fail closed (`dnd_unverified`)** | implemented (fail closed) |
| F2 | Org-level opt-out / suppression list | Gate checks `suppression_list` | verified (tests) |
| F3 | In-call "don't call me" suppresses instantly | The voice agent's `record_opt_out` tool, **plus** a fixed phrase check in 11 languages (`conversation/opt_out.py`) that does not depend on the AI. One transaction adds the suppression row, revokes consents and cancels queued jobs | verified (tests; spoken test calls in Telugu, English) |
| F4 | UCC complaint → remove the number immediately; proof within 5 business days | Suppression reason `complaint` | implemented (suppression only) |
| F5 | Complaint risk: 3+/5+ unique complaints in 10 days → suspension; first violation 15-day bar on **all** resources; second → 1-year blacklist (TCCCPR 25(5)–(6)) | Platform-admin alerting on complaints per org | pending (Phase 8) |

### G. Calling windows
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| G1 | Permitted hours: **not set by the 3rd Amendment**; customers set time-band preferences that the OAP scrubs | Platform window (default 09:00–21:00, `CALLING_WINDOW_*`) ∩ org window ∩ campaign window and weekdays, in the contact's time zone; the platform window is **also** checked in IST (all numbers are +91, so a contact's time zone can't move a call outside Indian hours; audit 2026-12-11 C2) | verified (tests) |
| G2 | Retries respect the window | Next attempt clamped into the window | verified (tests) |

### H. Disclosure
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| H1 | AI-identity disclosure at call start | Required to publish an agent (Phase 3); spoken before the greeting (Phase 6) | implemented (config) |
| H2 | Recording disclosure at call start | Same | implemented (config) |

### I. Data protection (DPDP Act 2023)
| # | Item | Platform behaviour | Status |
|---|---|---|---|
| I1 | Purpose limitation | Consent purpose must match the campaign category | verified (tests) |
| I2 | Retention settings | Per-org recording/transcript retention + nightly deletion job | implemented (nightly job; recordings kept 15 days) |
| I3 | Erasure workflow | `POST /contacts/{id}/erase` → PII removed, suppression kept, audited | verified (tests) |
| I4 | Access logs | Audit on contact changes, consent, suppression, imports, campaign actions | implemented (recordings: Phase 7) |
| I5 | Encryption in transit and at rest | TLS everywhere; RDS, S3, ElastiCache encryption | prepared: HTTPS (Caddy), encrypted disk and S3 in `infra/terraform`; not deployed |
| I6 | Data residency in India | All storage in ap-south-1; vendor data locations reviewed | pending |
| I7 | PII-free logs | Phone numbers masked in logs | verified (tests): phone numbers and e-mails removed from logs and Sentry |

### J. Prohibited
| # | Item | Status |
|---|---|---|
| J1 | No features that bypass DND, consent, or provider safeguards | implemented (gate is re-run at every dial; no override switch) |
| J2 | No personal SIM numbers for commercial calling | implemented (series `other` allows nothing) |
| J3 | Media anchoring respected (India ↔ India only) | pending (Phase 5) |

## Compliance gate

`compliance.gate.is_callable(...) -> GateResult(allowed, reasons)` is pure, deterministic code and never calls an LLM. It returns **every** failing reason, so the UI can show all of them. It runs at campaign start (preflight) and again immediately before every dial. Checks:

- the org's KYC is approved;
- the org's A2P declaration is confirmed and the calling number is declared;
- the number is active, its series allows the campaign category, and the BFSI/landline rules hold;
- DLT is ready for the series (PE ID and an approved header);
- the contact is active and not suppressed;
- for promotional calls, the preference/DND check passes (fails closed);
- valid consent exists for the purpose, unrevoked and unexpired, and DLT-registered for promotional;
- the call falls inside the calling window in the contact's time zone.
