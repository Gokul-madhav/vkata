# Local release report

Date: 2026-12-23 · Branch: `reliability-audit-fixes` (not committed) · Checked on separate copies with their own database; the owner's data was not used.

**Answer: the software is ready for a small, supervised pilot. It is not live, and there are things only the owner can do first (section 5).**

## 0. Update, 24 December 2026: final version loaded on the local app

This is the newest result. Where a number below differs, this section is right.

| Check | Result |
|---|---|
| Python tests | 1,784 pass, 1 skipped (optional load test). The first run had 2 failures: tests that still expected the old wording of the offer rule. They were corrected and both files pass |
| Web tests | 171 pass; lint, format and types clean |
| Customer journey on a separate copy | 70 steps, 0 failed (fake phone line) |
| Offer rule, real AI by text | 24 of 24 right (English, Hindi, Telugu) |
| Cancel and lead pages on a 360 px phone | Fit the screen, nothing cut off |
| Loaded on the owner's app | Migration 0023 to 0026; calls (78), agents (24), contacts (11) and the other counts the same before and after; `/health/all` OK |
| Judge scores (before the last small edits) | Business owner 8.7, engineering 8.8, going online 8.6, looks 8.4, end customer 8.3; no blockers |

**Known fault, not fixed:** asked in Hindi for a price of 800 rupees, the agent sometimes says "not four hundred, eight hundred rupees" (28 of 220 tries with one test sentence, old and new wording together). The right price is still said. Two changes to the wording were tried on large samples and did not cure it; it did not happen with 1,200 or 5,000 rupees.

**Not tested:** spoken calls with this version (the Sarvam account had no credits).

Backup from just before loading: `E:\vkata-savepoint\before-load-...` (database and stored files). The old program images were not kept.

## 1. Results against the gate

| # | Check | Result | Proof |
|---|---|---|---|
| 1 | Fresh setup from nothing | ✅ Pass | New empty copy started and healthy in 21 s (images already built) |
| 2 | Full customer journey | ✅ Pass (by script, fake phone line) | 73 of 73 steps on the new copy: sign-up, agent, knowledge, import, KYC, campaign, calls, booking link, team, password reset, no access between businesses |
| 3 | Compliance gates | ✅ Pass (automated tests) | Expired/missing consent, opt-out, wrong number series, outside hours, promotional calls: all blocked with a reason |
| 3b | "Don't call me again" during a call | ✅ Pass after two fixes (tests) | A Telugu test call was **not** saved, so a fixed check in 6 languages was added. The first version also blocked harmless sentences; it was rewritten twice and passes about 180 test sentences, most of them written by the reviewer. Unusual wording can still be missed; the AI's own check is the second net. Not yet heard on a real call |
| 4a | Worker killed in the middle of a campaign | ✅ Pass | 40 contacts: none called twice, none skipped, the 2 cut-off calls closed. My test stopped watching with 1 call still waiting |
| 4b | Redis restarted in the middle of a campaign | ✅ Pass | 40 contacts: none twice, none skipped, no stuck lines, campaign finished; 5 calls cut off |
| 4c | Duplicate and out-of-order phone company messages | ✅ Pass (automated tests) | `test_telephony.py` |
| 4d | Voice engine restarted during a live call | ⚠️ **Not fully tested** | It waits for open calls before stopping (tested with an idle connection). A spoken call could not be tried: the Sarvam account ran out of credits |
| 5a | 20+ conversations in 3 languages | ✅ Done: 21 | Telugu, English, Hindi: prices, bookings, call-backs and "are you a robot?" were answered correctly. Two faults found and fixed (3b, and not looking up facts in Telugu/Hindi) |
| 5b | Reply time | ⚠️ Better, target missed | Middle value **1.30 s**, 95% under **1.66 s** (56 replies, browser). Target 1.0 s. Side by side, the new early reply took the middle value from 1.70 s to 1.40 s (11 replies each) |
| 5c | Call analysis accuracy | ✅ Pass after a fix | Main result right in **25 of 26** (9 of 21 before). The expected answers were set by us, and the rule was improved on the same calls, so expect a little less on new calls |
| 6 | All automated checks | ✅ Pass | See section 2 |

## 2. Automated checks

| Part | Result |
|---|---|
| Python (api, worker, voice engine, shared) | over 1,040 passed, 0 failed, 1 skipped (the load test, which is optional); lint, format and types clean |
| Web app | 96 passed; types clean; lint 0 errors, 16 warnings |
| Production package | Local rehearsal with stand-ins for S3 and the HTTPS certificates: 19 of 19 checks, automatic rollback, backup and restore. The later changes to the deploy scripts were tried with pretend AWS and Docker commands. **Real AWS, GitHub sign-in and real certificates have never been tried** |

## 3. What was fixed on the way

- One contact already on a call no longer stops that campaign for everyone else.
- One business's long campaign can no longer hold all the phone lines.
- **Customers don't pay when our side fails:** the voice never started, the voice provider had no credits, or we lost track of the call.
- Automatic calls leave at least 5 minutes between two calls to the same person, and a lead page can cause at most 3 automatic rings to one number in 24 hours, retries included ("Call now" pressed by your team is extra).
- When the voice provider has no credits, automatic calls pause for 5 minutes at a time. People who were rung just before that are normally called once more later (not if the campaign had already finished).
- A new landline waits until the Vakta admin confirms whose it is. Before, any invented landline showed "Ready".
- The lead form promises a call only when a call is really planned, and the agent no longer promises to send WhatsApp messages itself.
- The website no longer says that every call is recorded, and the agent page warns when calls won't be recorded.
- Failed calls say in plain words what happened and what to do.
- Security: request size limits, private data kept out of logs, safer outgoing webhooks, website security policy, and the live site refuses to start with unsafe settings.

## 3b. Independent review

Three AI reviewers that did not build this tried to break it. First scores: owner experience 6/10, end customer 7/10, engineering 6/10, deployment 6/10. After the fixes, the same reviewers checked again: **owner 7, end customer 7.5, engineering 6.5, deployment 7.** They found more problems in that second round (listed below); these were fixed and tested too, but **the reviewers have not scored that last set of fixes**.

Fixed after the second round: "I am not interested, don't call me" was not recognised; a call where our voice never connected could still be charged if the caller hung up first; the deploy could never pass its own checks once the company details were filled in; a failed rollback left wrong records; an invited teammate got an extra empty business; a wrong GST number could still be sent.

## 4. Known limits

- **Telugu and Hindi are partly translated:** most settings pages are English. The language menu says so.
- **Bought credits end with the calendar month.** Buying on the 23rd gives 8 days. This is a business decision for the owner.
- A stopped background program (worker, beat, voice) sends no alarm by itself on AWS. The outside check only sees the website and api.
- Programs on the server share its AWS permissions, so a break-in could read (not delete) the database copies.
- Refunds made in Razorpay don't take the credits back by themselves.

- Reply time is above the 1.0 s target, and a real phone call adds the network's own delay.
- No real phone call has been made with this version.
- How many calls one server carries at once has not been measured. The live settings start at **2 at a time**.
- One server means one point of failure: up to 6 hours of data could be lost in the worst case, and incoming calls are not answered for about a minute during an update (longer if somebody is still on a call).
- Promotional campaigns stay blocked: there is no Do Not Disturb lookup.
- There is no way yet to delete a whole business's data in one step.

## 5. Before the first real customer (owner)

1. **Add Sarvam credits.** The account is empty (23 Dec), so agents can't speak, on phone calls too.
2. Turn off `RECORD_CALLS_SILENTLY`, and set calling hours to 09:00–21:00.
3. Change `JWT_SECRET`, and use new keys for the live site.
4. A lawyer's check of `docs/compliance.md`, above all recording and consent.
5. Put the code on GitHub (branch `master`), AWS account, domain, and a yes to the monthly cost (`docs/aws.md`). Then follow `docs/runbooks/deploy.md`.
6. Email sending (SMTP), Razorpay live keys, and the company details in `apps/web-next/src/pages/legal/company.ts`. Until they are filled in, customers have no way to contact you, and the live build refuses to run.
7. Publish each agent again, so it gets the newer speaking rules.
8. One real call to your own phone, before and after going live.

## 6. Go or no-go

| For | Answer |
|---|---|
| Testing on this computer | **Go**, after adding Sarvam credits |
| A small supervised pilot | **Go once** section 5 is done |
| Open sign-up for many businesses | **No-go**: measure the load, get the legal check, and add a second server first |
