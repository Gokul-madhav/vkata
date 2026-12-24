## 10. Security and multi-tenancy (keeping customers apart)

**Multi-tenant** = many businesses ("organizations") share one database. The big danger is business A seeing business B's data. vkata protects against it in **layers**:

1. **Login tokens.** A 15-minute access token (JWT) plus a 30-day refresh token in a secure httpOnly cookie, rotated on every use. If a stolen refresh token is reused, the whole session family is killed.
2. **Org on every request.** The website sends `X-Org-Id`. The api checks you are really a member of that org **on every request** (so removing someone works instantly).
3. **Roles.** owner > admin > manager > agent > viewer. Too low a role → 403. The website hides what your role can't do, and explains it if you open such a page by its address. Export needs a manager, buying credits needs an admin. Viewers can read, including phone numbers.
   **Platform admin** (the Vakta operator, separate from these roles): a user whose email is in `PLATFORM_ADMIN_EMAILS` and is **confirmed** (so nobody can claim it by signing up first). Only they reach `/api/v1/admin` (others get 404). They act inside one business at a time: the api sets that business's tenant context, so RLS still applies, and the change goes into that business's audit log.
4. **Row Level Security (RLS) in PostgreSQL**, the strongest layer. The api connects as `app_user`, which **cannot bypass RLS**. Each transaction sets `app.current_org_id`, and the database itself hides every row from other orgs. If the code forgets a filter, the database still blocks it. If the org is missing, **no rows** are visible.
5. **Cross-org access returns 404** (as if the thing doesn't exist).
6. **Plivo webhooks are signature-checked** (V3 signatures).
7. **voice-engine ↔ api** uses a service token with the org inside, plus a per-call token that expires in minutes and opens **one** audio stream (a second stream with the same token is refused; a real reconnect gets a new token from the Answer URL).
8. **Rate limits** (Redis) on login, sign-up, password reset, team invitations, test chat. Behind a load balancer set `FORWARDED_ALLOW_IPS`, or all visitors share one limit.
9. **Audit log** (append-only, the app cannot edit or delete it).
10. **Passwords** hashed with Argon2id.
11. **Secrets at rest** (Phase 9): webhook signing secrets, Google tokens, each business's Google client secret, and the pasted WhatsApp, Slack and HubSpot keys are encrypted (Fernet, `ENCRYPTION_KEYS`). No stored credential is ever sent to the browser: a webhook secret is shown once, Google tokens never.
12. **WhatsApp messages to customers** skip numbers on the do-not-call list, and can be switched on only after the admin confirms that customers agreed to WhatsApp. Test messages go only to the team's own number. **Outbound webhooks** (Phase 9) are HMAC-signed, go only to public `https://` addresses (checked again after DNS at every send, and the connection goes to exactly the checked address, so they can't be pointed into the private network), and follow no redirects.

13. **Public lead pages** (instant leads). `/p/{slug}` and `/api/v1/leads/{key}` need no login. They find the org through `instant_routes` (ids only), then run inside that org's RLS context. No call is made without a ticked consent box (saved as a consent record with the exact words), and the call still passes the full compliance gate. Rate limited per IP and per agent; the form has a hidden bot trap. One number gets at most 3 automatic calls in 24 hours from leads; more leads are saved as "held" for the owner to decide. The page is built from fixed fields (no HTML from the AI), every value is escaped, and it is served with a strict Content-Security-Policy and no script. The lead address can be replaced at once ("Make a new address"). Erasing a contact also clears their leads (name, number, form answers), and the number stays on the suppression list, so a new lead from it is not called. The **booking page** (`/book/{key}`) works the same way through `booking_links`: no login, that org's RLS context only, no script, strict Content-Security-Policy, bot trap, rate limits per IP and per business, and at most 3 upcoming bookings per number. It shows free times only, never who booked the others, and it places no calls.
14. **Incoming calls.** The incoming-call URLs are fixed (not signed per call), so only Plivo's V3 signature is checked; a request without it gets 403. The dialled number is looked up in `inbound_routes` (ids only) and the rest runs in that org's RLS context. Numbers switched off, or whose agent is deleted, leave the routes at once.
    **Cancel link of a booking.** Signed for one booking and only for this purpose; it stops working when the booking starts. A wrong or old link says nothing about any booking. Same limits as the booking page. The link is shown only to the person who just booked.
15. **First proof of an email.** Webhooks and app connections can be set up only with a confirmed email. Somebody could sign up with another person's email. So: the confirmation link works only when signed in to that account, and when the real owner proves the email first by a password reset or by Google / email link, the older sign-ins (phone, Google, password, open sessions) are removed.
    **Firebase sign-in.** The api checks each Firebase ID token itself: RS256 signature against Google's published keys (cached as long as Google says), audience and issuer = our Firebase project, not expired, signed in in the past, user id present. An existing account is joined to a Firebase user only when Firebase has **proved** the same email (Google, email link, or a confirmed email); otherwise the person is asked to confirm the email first, so a stranger can't take over an account by signing up in Firebase with someone else's email. A Firebase-only account has no usable password. After the swap, the session is the normal Vakta one (tokens, roles, RLS unchanged). Phone sign-in users give an email, which Vakta asks them to confirm. Rate limited like login.
16. **Private data in logs.** The private keys in booking-cancel (`/book/cancel/...`) and lead (`/leads/...`) links are hidden in the api and web server logs. Phone numbers and emails are blanked out of every api and worker log line and every Sentry report (`apps/api/app/core/privacy.py`); database errors don't show the values. Sentry is off until `SENTRY_DSN` is set.
17. **Request size.** Bodies over 4 MB are refused (uploads: a little over the largest allowed file), and an Excel file that unpacks to something huge is refused.
18. **Production start-up check.** With `ENVIRONMENT=staging` or `production`, the api and worker refuse to start if a setting is dangerous: example passwords (database, storage, secrets), addresses that are localhost or not https/wss (`PUBLIC_API_URL`, `PUBLIC_VOICE_WS_URL`, `BROWSER_VOICE_WS_URL`, `WEB_BASE_URL`, `CORS_ORIGINS`, `GOOGLE_OAUTH_REDIRECT_URL`), no real email sender, no Plivo keys, no `PLATFORM_ADMIN_EMAILS`, a bad `ENCRYPTION_KEYS`, Razorpay without its webhook secret, or a developer switch left on. Production also refuses Razorpay test keys and debug logs, and hides the API description pages.
19. **No double or endless calls.** A number is never on two calls at once, and is not rung again by a campaign in the 5 minutes after a finished conversation. When phone lines are short, businesses take turns.

Details: `docs/decisions/0005-auth-and-tenancy.md`.

---

## 11. India compliance rules (why calls get blocked)

India (TRAI rules + DPDP data law) is strict about automated calls. Before **every** dial, the **compliance gate** (`apps/api/app/modules/compliance/gate.py`) runs. It is plain code (never AI) and returns **all** reasons that fail:

- Organization **KYC approved**
- **A2P declaration** confirmed and the number declared
- Number series fits the call type (e.g. 1600/1601 series, 140 for promotional)
- **DLT** entity ID and an approved header
- Contact is active and **not on the do-not-call list** (taking a number off the list needs a reason, which is saved in the audit log)
- **Promotional** calls need a DND check → currently **always blocked** (no DND lookup yet)
- **Valid consent** for that purpose (not revoked, not expired)
- Inside the **calling window** in the contact's time zone, **and** inside the platform window (09:00–21:00) in **India time**. Only Indian (+91) numbers are called, so a contact saved with another time zone can never be called at night in India

**How long we keep calls.** Recordings are deleted 15 days after the call (our file and Plivo's copy; `organizations.recording_retention_days`). The words of a call are removed after 180 days (`transcript_retention_days`). The short summary stays.

**Secrets.** Set your own `JWT_SECRET` and `ENCRYPTION_KEYS`; production refuses the defaults. Changing `JWT_SECRET` signs everyone out. Never lose `ENCRYPTION_KEYS`: saved integration keys can't be read without it.

**Test calls.** A manager can ring any number from the test console, but must tick that the person agreed to it. The tick is saved in the audit log.

An opt-out said on a call is saved by the agent's tool; if that fails, it is saved anyway when the call ends with reason `opt_out`. Production refuses to start with `DIAL_ALLOWLIST` set (those numbers could be test-called by any organization).

**Who approves KYC and DLT headers.** When `PLATFORM_ADMIN_EMAILS` is set, a business can only **submit** its KYC (status "submitted") and its numbers start with the DLT header "pending". Only the platform admin (Vakta admin → Businesses / Numbers) marks them approved or rejected, and only then does the gate let calls through. If a business changes its KYC document after approval, it goes back to "submitted". A rejection always has a reason, which the business can read. Without `PLATFORM_ADMIN_EMAILS`, businesses still self-attest (old behaviour, for local testing).

So if a campaign "doesn't call anyone", check *Settings → Compliance* and the contacts' consent first.
Details: `docs/compliance.md`, `docs/decisions/0007-contacts-compliance-campaigns.md`.

**A new landline is checked by you first.** A business can type any number, so a landline it adds shows "Being checked" and cannot call until the Vakta admin approves it (Admin → Numbers → "Owner check"). Landlines added before 23 Dec 2026 keep working. This applies when `PLATFORM_ADMIN_EMAILS` is set.
