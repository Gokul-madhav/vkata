# Switching fully to the new app: checklist

The new app is `apps/web-next`. The old one (`apps/web`) is retired. Checked on 23 December 2026.

## Every old address works in the new app

| Old address | In the new app |
|---|---|
| `/login`, `/register`, `/forgot-password` | Same address (also Google, phone code and email link when Firebase is on) |
| `/reset-password#token=...`, `/verify-email#token=...`, `/invite#token=...` | Same address, so links in emails already sent work |
| `/onboarding` | Same |
| `/` | Home when signed in; the public front page when not |
| `/agents`, `/agents/new`, `/agents/:id`, `/agents/:id/test` | Same |
| `/knowledge` | Same |
| `/contacts`, `/contacts/import`, `/contacts/:id` | Same |
| `/campaigns`, `/campaigns/new`, `/campaigns/:id`, `/campaigns/:id/edit` | Same |
| `/calls`, `/calls/:id` | Same |
| `/followups`, `/analytics`, `/integrations`, `/billing` | Same |
| `/settings/team`, `/settings/org`, `/settings/compliance` | Same |
| `/status` | Same; server names and checks only for the platform admin |
| `/phases` | Platform admin only (others go to Home) |

No redirects were needed: no address existed only in the old app.

## Every old action works in the new app

Each request the old app could send to the api was compared by name with the new app. All of them are there, and each one is used by a screen.

Only in the new app: build an agent with AI, instant leads, incoming calls, calendar, buying credits and plans, the assistant, the admin page, policy pages.

## Before going online

- [x] No link to the old app is left
- [x] Security rules (CSP) tested in Chrome: all screens, microphone, live voice, stored files, Razorpay, Firebase sign-in
- [ ] `WEB_BASE_URL` points to the new app (links in emails use it)
- [ ] Company details filled in `apps/web-next/src/pages/legal/company.ts`
- [ ] `apps/web` and its Docker file and CI job removed, once the owner agrees
