# ADR 0005: Auth and multi-tenancy (Phase 2)

Status: **Accepted** · 2026-11-29 · built under your Phase 2 go-ahead.

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **Argon2id** via `argon2-cffi` 25.1 defaults (RFC 9106 low-memory profile); `check_needs_rehash` upgrades hashes on login | Master prompt §A; memory-hard; parameters can rise without a migration |
| 2 | **Password policy** (NIST SP 800-63B style): 10–128 chars, not a common password, at least 4 distinct characters, must not contain the email's local part. No composition rules | Composition rules push users to predictable patterns; length + blocklist works better |
| 3 | **Access token**: HS256 JWT (PyJWT 2.15), 15 min, audience `vkata:access`, claims `sub, iss, aud, iat, exp, jti, sv`. **No org in the token**: the org comes from `X-Org-Id` and is resolved against membership on every request | A role change or removal takes effect immediately, not after the token expires |
| 4 | **`users.session_version`** in the token (`sv`); a password reset bumps it, killing all earlier access tokens instantly | An "issued-before" timestamp check failed in testing: `iat` has one-second precision |
| 5 | **Refresh token**: 256-bit opaque string, only its SHA-256 stored; httpOnly, Secure, SameSite=Strict cookie on path `/api/v1/auth`; 30 days; rotated on every use. A **reused** token revokes the whole family and is audited. `SELECT … FOR UPDATE` serialises concurrent refreshes | Theft detection (OAuth 2.0 Security BCP); JS never sees the token |
| 6 | **Browser refresh is single-flight and cross-tab serialised (Web Locks)**. Under React StrictMode and with several tabs open, parallel refreshes would otherwise look like token reuse and sign the user out | Found while designing the client; covered by the client tests |
| 7 | **Email verification and password reset**: signed JWTs with a purpose-specific audience plus an HMAC **fingerprint** of the state they change (email for verify, password hash for reset). Single use without a token table: once the state changes, the fingerprint no longer matches | Stateless and single-use; a reset link dies when the password changes |
| 8 | **Links carry tokens in the URL fragment** (`/verify-email#token=…`, `/reset-password#token=…`, `/invite#token=…`), never in the path or query | Fragments are not sent to servers, so tokens stay out of nginx/CDN logs and Referer headers. Changes `frontend-map.md`'s `/invite/:token` to `/invite#token=` |
| 9 | **Email sender interface** with only a console implementation (dev): the full message, including the link, goes to the api log with the recipient masked. Settings refuse `EMAIL_BACKEND=console` in staging/production | No real provider yet (phase scope). A provider such as SES comes with deployment |
| 10 | **Sign-up creates the organization** (contract: "RegisterRequest → AuthTokens (+ creates org)"). Unverified users can sign in; **inviting needs a verified email** | Stops a fresh account from mass-mailing invitations |
| 11 | **Invitations**: 256-bit token (hash stored), 7 days, accept only by a signed-in user whose email matches; accepting proves the inbox and marks the email verified. Re-inviting the same email revokes the old link (partial unique index: one pending invitation per email per org) | Prevents forwarded links being used by someone else |
| 12 | **Role rules**: owners grant any role; admins grant up to admin and cannot touch owners; nobody changes their own role; the last owner can't be demoted or removed; members can leave | Stops privilege escalation and lock-out |
| 13 | **RLS roles**: the api connects as **`app_user`** (LOGIN, NOSUPERUSER, NOBYPASSRLS, not the owner), created by migration 0002 with `APP_DB_PASSWORD`. Migrations run as the owner through `DATABASE_MIGRATION_URL`. A one-shot **`migrate`** compose service runs before the api | data-model.md §6. Superusers and table owners bypass RLS, so the app must not be either |
| 14 | **RLS context per transaction**: `set_config(…, is_local => true)` for `app.current_org_id`, `app.current_user_id`, `app.invite_token_hash`, re-applied by a `TenantSession` `after_begin` hook. Policies use `NULLIF(current_setting(…, true), '')::uuid`, so a missing context hides every row | Survives commits; nothing leaks between pooled connections. `NULLIF` is needed because a custom setting reads as `''`, not NULL, once it has been set in a session |
| 15 | **Policies**. `organization_members`: read your org's rows or your own memberships (the org switcher); writes only within the org. `invitations`: read your org's, or the single row whose token you hold. `audit_logs`: read your org's; insert your org's or account-level (NULL org) rows; **no UPDATE/DELETE grant**, so it is append-only for the app | Least privilege per access path |
| 16 | **`audit_logs.created_at` is set in Python** | Postgres applies SELECT policies to `INSERT … RETURNING`; account-level rows (NULL org) would fail. Without a server default, SQLAlchemy issues a plain INSERT. Observed in testing |
| 17 | **Rate limits** in Redis, fixed window, keys built from a SHA-256 of the IP, email or user ID (no raw PII in Redis). Defaults: login 20/5 min per IP and 5/5 min per email; sign-up 10/h per IP; forgot/reset 10/h per IP and 3/h per email; resend verification 3/h per user. All configurable | Phase 2 scope: login, sign-up, reset |
| 18 | **Cross-tenant access returns 404** (`org_not_found`, `member_not_found`); a member with too low a role gets 403 (`insufficient_role`) | api-contract.md conventions |
| 19 | **Web**: TanStack Query 5.108 for server state; forms are plain React state (react-hook-form/zod from `frontend-map.md` are **not** added: the forms are small, so fewer dependencies) | Minimal dependencies (master prompt) |

## Deviations from the Phase 0 drafts

- **IDs stay UUIDv4** (data-model.md says UUIDv7). Python 3.12 has no `uuid7`; revisit with a vetted library or Python 3.14.
- **New endpoint** `POST /invitations/preview` (the token holder sees the org name and role before accepting). `MemberOut` gains `organization_id`.
- **New column** `users.session_version` (#4).

## Verified (2026-11-29)

- PyPI: `pyjwt` 2.15.1, `argon2-cffi` 25.1.0, `email-validator` 2.4.0; npm: `@tanstack/react-query` 5.108.4 (peer React ^18 || ^19). Versions are locked in `uv.lock` / `package-lock.json`.
- Postgres behaviour observed in the test suite: an RLS-violating insert raises "new row violates row-level security policy"; `INSERT … RETURNING` fails when the SELECT policy hides the new row (#16); `app_user` has `rolsuper = rolbypassrls = false`.
- Secure cookies on `http://localhost`: accepted by Firefox since 75 ([Mozilla bug 1618113](https://bugzilla.mozilla.org/show_bug.cgi?id=1618113)) and by Chrome ([httpwg issue 2605](https://github.com/httpwg/http-extensions/issues/2605)); **Safari refuses them** ([WebKit bug 232088](https://bugs.webkit.org/show_bug.cgi?id=232088), [WebKit bug 231035](https://bugs.webkit.org/show_bug.cgi?id=231035)). Local Safari testing needs `COOKIE_SECURE=false` (refused outside local). Guidance: [web.dev: when to use local HTTPS](https://web.dev/en/when-to-use-local-https).

## Open items

- On RDS the migration role is not a superuser, so `FORCE ROW LEVEL SECURITY` will also apply to it if a future migration *reads or writes data* in tenant tables. Such migrations must set the org context or use a dedicated BYPASSRLS role (`app_system`, data-model.md §6.4, Phase 4+). **UNVERIFIED** whether RDS lets `rds_superuser` grant BYPASSRLS; check in Phase 10.
- The "last owner" check is not locked against two owners removing each other at the same moment. That is rare, and it is recoverable by support. Add a row lock if it ever matters.
- Forgot-password response time differs slightly when an email is sent (enumeration by timing). This is negligible with the console sender; move sending to the worker with the real provider.
- Access tokens stay valid up to 15 min after logout (by design; refresh is revoked). Password reset revokes them instantly (#4).
