## 4. The 5 programs, one by one

All of them run as Docker containers (see `docker-compose.yml`).

### 4.1 `web`: the website (`apps/web`)

- **Tech:** React + Vite + TypeScript + Tailwind CSS. TanStack Query for loading data.
- **What it does:** every screen the business user sees: sign up/login, AI agents, knowledge base, contacts, campaigns, calls, compliance settings, team, status page.
- **How it talks to the backend:** only through the api's REST endpoints (`apps/web/src/api/*.ts`).
- **Locally:** built to static files and served by nginx on **http://localhost:5173**.
- **How the screens are laid out (same on every page):**
  - **Left menu** with icons, in groups: *Home, Analytics* · *Build* (AI agents, Knowledge base) · *Calling* (Contacts, Campaigns, Calls, Follow-ups) · *Settings* (Team, Organization, Compliance, Integrations, Billing & usage) · *Project* (Test by phase, System status). The organization switcher is at the top; theme (System/Light/Dark) and sign-out are at the bottom. On a phone the menu slides in from the **Menu** button.
  - **Page header**: back link, title, status badges, a one-line description, and the page's main buttons on the right.
  - **Panels**: every block is a card with a title row (and its buttons) on top. Lists are tables inside a panel with the filters above and the Previous/Next buttons below.
  - **Detail pages use two columns**: the main work on the left, facts on the right. Call page: recording, transcript, AI analysis, cost and latency on the left; details, status history, follow-ups, webhooks and usage on the right. Campaign page: progress and live calls on the left, settings on the right. Contact page: consent and timeline on the left, details and "stop calling or remove" on the right.
  - Dates are shown short ("3 Dec, 5:55 pm"; the year only when it is not this year).
  - The shared building blocks live in `apps/web/src/components/ui/` (`Page.tsx`: PageHeader, Panel, EmptyState, DetailList; `Button.tsx`: Button, LinkButton; `Icon.tsx`: built-in icons; `styles.ts`: button and table styles).
- **Key screens** (`apps/web/src/pages/`):

| Folder | Screens |
|---|---|
| `auth/` | Login, Register, Verify email, Forgot/Reset password, Accept invite |
| `agents/` | Agent list, 6-step creation wizard, Agent page (tabs), Test console, Voice console |
| `knowledge/` | Upload documents, FAQs, search |
| `contacts/` | Contact list, contact page, CSV/Excel import |
| `campaigns/` | Campaign list, create form, live campaign page |
| `calls/` | Call history with **search, filters, sort and pages**, test call form (one row) with test numbers folded under it, call details (contact, campaign, agent, **AI call analysis with corrections**, transcript **synced to the recording**, latency, webhooks) |
| `analytics/` | Analytics: filters, KPI tiles, calls over time, outcome/intent/sentiment/satisfaction bars, campaign and agent tables |
| `followups/` | Follow-ups: open/overdue/mine filters, assign, priority, due date, notes, schedule a callback |
| `billing/` | Billing & usage: plan, limit meters, "calls paused by your plan" notice, usage per metric, minutes per day, switch plan (owner) |
| `integrations/` | Integrations (admin): Google Sheets connect/disconnect, webhook endpoints (secret shown once, test event, new secret), delivery log with replay |
| `settings/` | Organization, Team (invite members), Compliance (KYC, DLT, numbers) |
| other | Home (**overview dashboard**: last 30 days), Onboarding, Status, Phases ("test by phase") |

### 4.1b `web-next`: the new website (`apps/web-next`, Phase 11)

- **What it is:** the new Vakta website, rebuilt on a component kit. Look since 2026-12-14: **"Studio"**: a soft grey frame with the menu on it, the page inside a white rounded panel, violet accent, Inter font, a deep plum "hero" box on Home (`docs/ui/brand.md`). It uses the **same api** as the old website; nothing in the backend is duplicated.
- **Locally:** **http://localhost:5174** (built, nginx). For hot reload while developing: `make web-next-dev` → http://localhost:5175.
- **Languages:** English, Telugu and Hindi from day one (switch in the top bar; `src/i18n/locales/*.json`). Telugu and Hindi need a native speaker's review.
- **Layout:** left menu: the workspace card on top (click it to switch organization or sign out), **Search** (opens the **Ctrl+K / ⌘K command palette**), **Home**, then four groups: *Agents* (Your agents with a count and each agent listed under it, Knowledge, + New agent) · *Results* (Calls, Follow-ups, Analytics) · *Calling* (Campaigns, Contacts) · *Workspace* (Numbers & compliance, Integrations, Billing & usage, Team, Organization) · *Platform* (**Vakta admin** and **Component kit**, only for the platform admin). At the bottom: a "Prefer the old look?" link to the old app and a **Minutes left** card (from billing) with "Add minutes". The menu can be collapsed to icons. Top bar (inside the white panel): collapse button, organization / page name, a **"N on calls · M at once"** pill (live, from billing, refreshed every 15 s), **Take the tour**, language, help, theme.
- **Guided tours** (`src/app/tour.tsx`): a page can offer a tour (`usePageTour`); "Take the tour" runs the current page's tour, or the Home tour from any other page. A tour dims the screen, lights up one part at a time and shows a card ("3 of 8", Next / Back / Skip tour; arrow keys and Esc work). **Home tour** (8 stops): the describe box, call modes, agents, minutes, calling number, calling, results, then "Describe my first agent". **Agent tour** (8 stops): call flow, edit-with-AI, persona, voice, rules, knowledge, publish, test console; it opens by itself the first time an agent is built. Tours seen are remembered in the browser.
- **First visit:** a manager with no agents yet sees a full-screen **"Hi Ravi. How would you like to start?"** with two cards: *Guide me step by step* (starts the Home tour) or *I've done this before* (jumps to the describe box). Shown once per browser.
- **Setup guide** (`src/app/SetupGuide.tsx`, managers and up): a dark bar in the bottom-right corner with a progress ring ("2/6"), the next step and a **Do it** button. Click it for the full list, or make it a small ring, or hide it. The six steps tick themselves from real records: build an agent, a test call made, an agent published, an active calling number, contacts added, a campaign started. It disappears when all six are done.
- **Status colours have fixed meanings everywhere:** green = ok, amber = needs attention, red = blocked/failed, grey = neutral, turmeric = hot/live. A status always shows an icon and a word too.
- **Integrations page (`/integrations`), three tabs:** *Apps* (a tile for each app; it opens the app's own screen with its settings and recent activity), *Webhooks*, *Activity* (everything sent, with the reason when something was left out). Each one shows a step-by-step guide with drawn example screens and a box for each key ("Show me where" jumps to the right step). Google then opens its sign-in page; keys saved for one Google app also work for the other. The steps are in `connectGuides.ts`, logos in `src/assets/apps/`. On the WhatsApp card you switch on messages, choose a template, say what goes in each blank, and send a test to your team. The old web app shows only Google Sheets.
- **Company and policy pages (Dec 2026):** public, no login: `/about`, `/contact`, `/pricing`, `/terms`, `/privacy`, `/refunds`, `/delivery` (`src/pages/legal/`). Razorpay checks these before it turns on live payments. The text is in `content.ts`; the business name, address, phone, email and grievance officer are in `company.ts` (an empty one shows as an amber "to be added" mark). Every footer links to them, and sign-up and Buy credits link to the terms. If prices, credit rules, vendors or data handling change, change these pages too.
- **Landing page (Dec 2026):** `/welcome` is the public front page (signed-out visitors at `/` go there). A 3D "voice globe" (canvas, no library) and a tilting 3D phone in the top section, sections that slide in as you scroll, a scroll progress bar, and a **walkthrough** where the phone screen changes as you scroll through the 8 steps (build, test, publish, instant leads, incoming calls, campaigns, results, assistant). Hands-on sections (`Interactive.tsx`, nothing is sent anywhere): a **sample call** (pick a business and language, ask questions, watch the notes fill in), **Everything inside** (all features in tabs), a **rules check** (switch consent, approval, do-not-call and time to see a call allowed or blocked) and a **plan finder** (sliders show the plan that fits). Also credit packs and FAQ. Plan, pack and add-on prices on this page are typed in `details.ts` and `copy.ts`: change them there when you change them in Vakta admin. Respects "reduce motion". Text in `src/pages/landing/copy.ts` and `details.ts` (English).
- **Assistant (Dec 2026):** the chat bubble bottom-right on every page (`src/app/Assistant.tsx`, api module `assistant`). The setup guide moved left to make room.
- **Billing & usage (`/billing`, Dec 2026), four tabs:** *Overview* (credits left, when they may run out, where they went, plan limits), *Usage* (minutes each day, by agent, by campaign, technical details), *Plans and credits* (buy credits, add-ons, switch plan with a question first), *Payments* (history with CSV, admins and owners only).
- **Buy credits (Dec 2026):** a card on Billing & usage opens Razorpay's payment window (`src/pages/settings/BuyCredits.tsx`).
- **Helpers (Dec 2026):** Home shows the **six setup steps** at the top (ticked from real records, the next one with a "Do it" button; the floating setup guide stays off Home); the agent page has **Ring my phone** (a one-click test call from the published version to one of your test numbers); the lead page tab has a **share kit** (QR code to download, Share on WhatsApp, a ready line for an Instagram bio).
- **Sign-in:** when the four `FIREBASE_*` web settings are set (build-time), `/login`, `/register` and `/forgot-password` use **Firebase Authentication**: Continue with Google, phone number + SMS code, email sign-in link (`/login/email-link`), or email + password. The Firebase SDK loads only on these screens. Without the settings, the old email + password screens stay.
- **What works today (every screen of the old website, on real data):** sign in, sign up, forgot/reset password, verify email, accept invite, create organization; **Overview**; **Calls** (calls grouped by day, each with a sentence on what happened; quick views with counts; search, filters in the address bar, saved views, CSV export; **Make a call** rings any number; a call opens in a side drawer or full page: summary first, then recording + waveform and synced transcript, with cost and technical details folded); **Agents** (4-step new-agent wizard, editor with tabs, publish + versions, test console with text, voice and a real phone call); **Knowledge**; **Contacts** (list, contact page with consent and timeline, CSV/Excel import); **Campaigns** (4-step wizard, readiness check, launch/pause/stop, live calls panel); **Follow-ups** (list with quick chips, or a board by status); **Analytics**; **Integrations**; **Billing & usage**; **Team**; **Organization**; **Compliance**; **System status**; **Test by phase**; **Component kit**. The old website on :5173 still runs and is reachable from "Use old app" until Phase 15 makes web-next the only website.
- **Home page (new layout 2026-12-19):** greeting and date, setup steps left, the agent builder, then *Last 30 days* (four numbers and a chart), *Your agents*, *Recent calls*, *Follow-ups*, *Campaigns* and *What came out of the calls*. Each list loads alone, so one failing does not hide the rest. A new organization sees only the steps, the builder and the template cards; once there is an agent, the builder is smaller and templates are small buttons. Viewers see the results without the builder. Code: `src/pages/OverviewPage.tsx`, `src/pages/home/`.
- **Calendar (`/calendar`, `src/pages/calendar/`):** a month view; click a day to see its bookings and free times. Click a free time (or **Book a slot**) to book by hand; a booking can be changed, cancelled, marked done or "did not come". **Block time** for holidays or lunch. Bookings by an agent have a tag and a link to the call, and the call page shows the booking. The page refreshes itself every 10 seconds. **Booking hours** (managers) sets when agents may book.
- **Rules tab (`pages/agents/RulesSection.tsx`):** same style as Call flow, no text boxes. Click a rule, a doubt, the goodbye or the transfer number and type on the words; Enter starts the next rule. A line left empty is not saved. Call limits are sliders. The shared pieces of both tabs are in `pages/agents/plain.tsx`.
- **Call flow tab (agent page, `pages/agents/FlowSection.tsx`):** the call as a script from top to bottom: greeting, numbered steps (what the agent does, a line it could say, when it goes to the next step), how the call ends. Details to collect are a list at the side. No text boxes: click a step or a detail and type on the text itself, then Save draft. The "could say" line is stored inside the step's instructions as `For example: '...'`, the way the agent builder writes it (`lib/callStep.ts`).
- **Compliance page (`/settings/compliance`):** a line at the top says if you can call yet and how many things are left (`lib/readiness.ts` follows the order of the API's gate; it is only for showing, the gate still decides on every call). Below: your business (documents, A2P, DLT), calling numbers with the reason when one is not ready, calling hours, and the do-not-call list. Each line opens to change only that part.
- **Agent builder (home page):** managers see a dark box at the top of Home ("What should your first AI agent do, Ravi? in English"): describe the agent in a sentence (type, or tap the mic and speak; when empty, the box types example jobs to show what to write), pick the call language and "natural spoken", pick how it calls (Campaign; Instant leads and Incoming calls later), or start from a template card. The questions page shows numbered circles that turn green when done; "Building your agent…" ticks off its steps. Then 5 quick questions (business, next step, details to collect, how to answer the main objection, what never to say), each skippable, then the agent is written and opened as a **draft** on its new **Call flow** tab. Nothing calls anyone until you publish and start a campaign. "Instant leads" and "Incoming calls" are shown as coming later. The written agent follows a proven call shape: a greeting that checks it is the right person ("హలో అండి, {{name}} గారితో మాట్లాడుతున్నానా?"), then reason for the call, qualifying questions one at a time, value and doubts, an agreed next step (time + WhatsApp), and a warm close. Every step has a natural example line in the call language and a clear "move on when"; capture fields always include the next-step time, contact channel and interest level; likely questions the owner's facts answer are added as "Q: … A: …" to the business info.
- **{{name}} in the greeting:** the greeting (and anything in the prompt) may say `{{name}}`. On a call it becomes the contact's name; if the contact has no name, the greeting is skipped and the agent opens the call in its own words. The test consoles use the sample name "Ravi". Code: `apps/api/app/modules/agents/personalize.py`.
- **Edit with AI:** on every agent page, a chat panel. You ask for a change in plain words; it shows each changed field before → after; **Apply** saves it as the draft (same checks as a manual save), **Undo** puts it back. Mic dictation uses the browser's speech recognition where available.
- **Pages load on demand:** each screen is its own small file the browser fetches the first time you open it (`src/app/router.tsx`).
- **After an update:** a tab that was already open still asks for the old files. The app notices, waits for the web server if needed, and reloads itself **once** to get the new version (`src/lib/loadPage.ts`).
- **Error pages:** users never see raw error text. Full pages in plain words, in all 3 languages: **404** (wrong address or deleted item), **402** (plan limit or credits used up, with a link to Billing), **403** (role not allowed), **500** (something broke), plus "can't connect" and "this page did not load". If one screen breaks, the menu stays. Technical details go only to the browser console. Code: `src/components/kit/ErrorPage.tsx`, `src/pages/RouteErrorPage.tsx`; a screen uses `<ErrorState page ... />`.
- **Building blocks:** `apps/web-next/src/components/kit/` (Button, inputs, Switch, SegmentedControl, StatusPill, Card, StatTile, Tabs, Dialog, Drawer, Toast, Tooltip, loading/empty/error states, PageHeader, CommandPalette, Wordmark, Notice, DataTable, FilterBar + DateRangePicker + SearchBox, SavedViews, DropdownMenu, AudioPlayer, TranscriptView, ChartCard + BarList + TrendChart, Timeline, Stepper, ChipInput, Combobox, Kanban). Design tokens: `apps/web-next/src/styles/index.css`.
- **Translations:** a test (`src/i18n/keys.test.ts`) fails if any screen uses a text key with no English text. Menus, common words, statuses and page titles are in Telugu and Hindi; longer help text on the new screens still falls back to English.

### 4.2 `api`: the main brain (`apps/api`)

- **Tech:** Python, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic migrations.
- **Port:** http://localhost:8000 (docs at `/api/v1/docs`).
- **What it does:** all business logic, all database writes, receives Plivo webhooks, answers the voice-engine.
- **Three doors into the api:**

| Door | Who uses it | Prefix | File |
|---|---|---|---|
| Public REST | The website | `/api/v1/...` | `app/api/v1/router.py` |
| Webhooks | Plivo (signed requests) | `/api/v1/telephony/...` | `app/modules/telephony/router.py` |
| Internal | voice-engine only (service token, hidden from public docs) | `/internal/v1/...` | `app/api/internal.py`, `internal_calls.py` |
| Ops | Health checks | `/health`, `/ready` | `app/api/ops.py` |
| Incoming calls | Plivo (V3-signed; fixed URLs of the incoming-calls Application) | `/api/v1/telephony/plivo/inbound/answer`, `/inbound/hangup` | `app/modules/telephony/router.py`, `app/modules/inbound/` |
| Public lead pages | People leaving their number (no login, rate limited) | `/p/{slug}`, `/api/v1/leads/{key}` | `app/modules/instant/router.py` |

- **Modules** (`apps/api/app/modules/`): each is a mini-app with `router.py` (URLs), `schemas.py` (request/response shapes), `service.py` (logic), `models.py` (database tables):

| Module | What it handles |
|---|---|
| `auth` | Sign up, login, tokens, email verify, password reset. **Firebase sign-in** (Dec 2026): `POST /auth/firebase` takes a Firebase ID token (checked against Google's public keys, `FIREBASE_PROJECT_ID`) and gives the same Vakta session as `/login`. It finds the account by Firebase user id, else links the account with the same email (only if Firebase proved the email), else creates the account + organization (asks for name, business name, and an email for phone sign-in). `AUTH_PASSWORD_LOGIN=false` turns off the old password endpoints |
| `organizations` | The business (tenant) and its settings |
| `members` | Team members and roles (owner, admin, manager, agent, viewer) |
| `audit` | Append-only log of who did what |
| `agents` | AI agents, drafts, publishing immutable versions, prompt building, test chat, voice test. An agent can now have a **call flow** (steps in order, each with "move on when") and **details to collect** (typed fields); both go into the system prompt (template `agent-prompt/v4`). **Voices:** all 222 Sarvam Bulbul v4 flash voices (`sarvam_voices.py`); any voice may speak any of the 6 agent languages, so one voice can speak for the whole agent. Recommended first: Kavitha and Pooja for Telugu (also Tamil and Malayalam), Chaitra and Chetan for Kannada, Ritu, Simran, Amit and Shubh for Hindi, Simran, Dev and Neha for English. The **Language & voice** tab goes in steps: 1 Languages, 2 Voice (one voice for all languages, or a voice for each), 3 Greeting. Nothing is blocked: when a voice was not made for a language, a yellow note says it may have an accent and offers better voices in one click (`src/lib/voiceFit.ts`) |
| `agent_builder` | **Build an agent from a few words** and **change it by chat**. `POST /agent-builder/questions` (options for 5 quick questions), `POST /agent-builder/build` (writes the whole agent and saves it as a draft), `POST /agents/{id}/assistant` (turns a request like "never offer discounts" into a proposed change; nothing is saved until you press Apply, which uses the normal draft update). One Claude call each, structured JSON output, model `AGENT_BUILDER_MODEL` (empty = `ANALYSIS_MODEL`), rate-limited per user |
| `knowledge` | Document upload, text extraction, chunking, embeddings, search |
| `contacts` | Contacts, tags, imports, consent |
| `compliance` | KYC, A2P, DLT, numbers, consent, DND, the **compliance gate** |
| `campaigns` | Campaigns, preflight checks, the **dispatcher** (who to call next), the **live campaign WebSocket** (Phase 8) |
| `calls` | Call records, the **call state machine**, test calls |
| `telephony` | Plivo provider, fake provider, webhooks, signatures, recordings, reconciliation |
| `conversations` | Transcript segments, turn metrics, follow-ups from the voice-engine |
| `analytics` | **Dashboard numbers** (Phase 8): totals, answer rate, minutes, outcome/intent/sentiment/satisfaction, campaign and agent tables, trends, latency p50/p95, cost per call; the shared call filters |
| `followups` | **Follow-up work** (Phase 8): list, assign, due date, priority, notes, schedule a callback |
| `appointments` | **Calendar** (Dec 2026): bookings made by the agent on a call or by hand, and blocked time. `GET /calendar`, `GET /calendar/slots`, `POST/PATCH /calendar/appointments` (agents and up), `PUT /calendar/settings` (managers and up: open days and hours, slot length, bookings at the same time, earliest booking, days ahead, agent booking on/off). Settings are kept in `organizations.settings.calendar`; the start values are Monday to Saturday 9:00-18:00, 30 minutes, one at a time. Times are in the organization's time zone. A lock per business stops two people getting the same slot. Erasing a contact also clears their bookings |
| `billing` | **Plans, limits and usage** (Phase 9): the plan each org is on, minutes/concurrency/agents/seats limits, daily usage totals, the billing-provider interface (today: "manual"). **Credits:** 1 credit = 1 minute of calls. Things that cost credits but are not calls (a lead web page: `INSTANT_PAGE_CREDITS`, default 2) are saved as a `usage_records` row (`credits_spent`) and count against the same monthly minutes. **Tests use credits too:** a text test costs what Claude costs, a web call costs Claude + Sarvam (rupees at list price, turned into credits with the plan's price per minute; on the free plan, the first credit pack's price). A test on a real phone is a normal call: 1 credit per minute from the plan. With no credits left, tests are refused (402) |
| `integrations` | **Outbound events** (Phase 9): signed webhooks with retries, delivery log and replay. **App connectors** (Dec 2026), one file each: Google Sheets, Google Calendar (bookings), WhatsApp (four messages with approved templates), Slack, HubSpot. They use the same queue and worker task as webhooks. New events: `call.missed`, `lead.interested`, `information.requested`, `appointment.booked`, `appointment.updated`. See `docs/integrations.md` |
| `inbound` | **Incoming calls** (Dec 2026): a phone number can be answered by an agent (`phone_numbers.inbound_agent_id`, set on the agent's **Incoming calls** tab: `GET/PUT /agents/{id}/inbound`). Plivo sends an incoming call to the Answer URL of one Plivo Application (`PLIVO_INBOUND_APP_NAME`, default `vkata-inbound`) → `/api/v1/telephony/plivo/inbound/answer`. vkata finds the business through `inbound_routes`, makes a `calls` row with direction `inbound` (`to_e164` = the caller, `from_e164` = our number, like every call), takes a concurrency slot and connects it to the voice-engine with the same XML as an outgoing call. Refused with a short spoken sentence when: no published agent, number switched off, minutes used up, all lines busy, or the caller is already on a call with us. The api creates/updates the Plivo Application and links the numbers to it on start-up (the tunnel address changes) and when numbers change ("Connect again" on the tab); it never contacts Plivo while no number answers calls. A caller who asks for a callback gets a follow-up, but it can't be scheduled automatically yet (no campaign behind an incoming call) |
| `instant` | **Instant leads** (Dec 2026): an agent that calls new leads a few minutes after they leave their number. Leads come from a **web page we build** (`GET /p/{slug}`, costs **2 credits**; the owner first fills a 3-step brief: business (name, what they do, customers, area, what makes them special, offers), a **look** (Fresh, Bold, Elegant, Warm, Minimal + colour) and the **form fields** (name and mobile always; email, city, best time, service, budget, message optional); the AI writes polished copy from those facts only; then changed for free by asking the AI, and look/fields changed for free on the "Look & form" card; the brief is kept on the page for a rebuild). The owner can add a **logo and up to 6 photos** (free): the first photo is the big top picture, the rest a gallery. Uploads are re-made by Pillow (JPG/PNG/WebP only, max 8 MB, resized, location and camera details removed) and served at `/p/{slug}/img/{id}` only while listed or from the **owner's own site** (a ready form link, or `POST /api/v1/leads/{key}` from their site, form tool or CRM). Each lead needs consent (a ticked box), which is saved as a consent record. The call joins the agent's always-on campaign (`campaigns.kind = instant`, hidden from the Campaigns list) and goes through the normal dispatcher and compliance gate. Settings: wait time (default 5 min), calling hours/days, what to do with a lead outside hours (call when hours open / hold / don't call), tries, number. A held lead (or one that came while not live) has a **Call now** button. Switching **Take leads** off cancels calls not yet made (their leads become "held"); deleting the agent stops its instant campaign. That campaign can't be changed from the Campaigns screens (409). Calls are always `service` category (web-form consent). The public page is rate limited per IP and per agent (`RATE_INSTANT_IP`, `RATE_INSTANT_AGENT`); the lead address only per agent, because a CRM sends every lead from one server |
| `assistant` | **In-app assistant** (Dec 2026): the chat bubble in the bottom-right corner of web-next. `POST /api/v1/assistant/chat` (any member) sends the conversation to Claude with **read-only tools** that look at the user's own organization (overview, agents, calls, campaigns, numbers, leads) plus `navigate` (opens a page) and `suggest_action` (offers a button). It never changes data itself: publishing an agent, switching Take leads on/off, pausing/resuming a campaign only happen when the user clicks the button it offers. Phone numbers are masked in what it sees. Warm, short replies. Settings: `ASSISTANT_EFFORT` (default low), rate limit `RATE_ASSISTANT_USER` (60 per 10 min) |
| `billing` (details) | `GET /billing/details`: where this month's credits went (call type, agent, campaign, other). `GET /billing/payments`: credits and add-ons bought. Counted live, with the same rules as the credit limit |
| `billing` (add-ons) | **Monthly add-ons** (Dec 2026), first one **Incoming calls**: an agent answers the business's numbers only while the add-on is active. Bought with Razorpay like credits: `GET /billing/addons`, `POST /billing/addons/order`, then the same `/billing/credits/verify` and webhook. A purchase is a `credit_purchases` row with `kind = addon_inbound`, 0 credits and `days`; when paid it covers `days` from the later of now and the current end (paying early adds on). Price and length in `addon_prices` (Vakta admin → Credit packs; starts at ₹999 / 30 days). Platform admin can give free days. `INBOUND_ADDON_REQUIRED=false` makes incoming calls free for everyone |
| `platform_admin` | **Vakta admin** (Dec 2026): screens for the Vakta operator, not a customer role. Who: users whose email is in `PLATFORM_ADMIN_EMAILS` **and** is confirmed (others get 404). Endpoints under `/api/v1/admin`: summary, every business (plan, credits used, KYC, numbers, team), one business (approve/reject KYC, mark the A2P declaration, put on a plan, give free credits, add a calling number, approve DLT headers, switch numbers on/off, unlink a number), every calling number, plans and prices (create, edit, hide), credit packs (replace the list). Each per-business action enters that business's tenant context first (RLS still applies) and is written to its audit log with the admin as actor. The admin can also **set the credits left** to any number, up or down (`PUT /admin/orgs/{id}/credits`); the difference is saved as a row with pack `admin_set`, and free credits taken away don't come back next month. Free credits are a 0-paise "paid" `credit_purchases` row (pack `admin_grant`). Platform rules (calling hours, consent days, DND) are shown read-only: they are env keys. **Providers** (`GET/PUT /admin/providers`): one choice of speech-to-text, AI model and voice engine for every business; it replaces what is saved in the agent each time a call or test starts (`agents/platform.py`), so old published agents follow it too. Businesses can't see or change it. Choosing Claude or GPT is refused while that key is missing in `.env` |
| `billing` (plans) | **Free plan** (code `trial`): 1 agent, 10 credits **one time only** (they never renew; what is not used stays). They come once per user, with their first business (`users.free_trial_used_at`, `subscriptions.free_credits`). **Paid plans are bought one month at a time**: `POST /billing/plan/order` (admins/owners) makes a Razorpay order; after payment the plan and a new month start at once, unused bought credits move along, and paying again adds a month. When `subscriptions.paid_until` passes, the business is back on Free. A plan given by the Vakta admin has no end. `BILLING_SELF_SERVE_PLANS=true` allows free switching (local trials only; production refuses it). **Agent limit:** the plan's, or the number the Vakta admin saved for one business (`organizations.max_agents`, `PUT /admin/orgs/{id}/agent-limit`, *Vakta admin → Businesses → Agent limit*). **AI helpers use credits:** the agent builder and the in-app assistant are charged by the AI tokens they use (a small part of a credit) and stop when no credits are left |
| `billing` (credits) | **Buying credits with Razorpay** (Dec 2026): 1 credit = 1 call minute. Packs: the ones the platform admin saved (`credit_packs` table, migration 0016), else `CREDIT_PACKS` (default 100 for ₹499, 500 for ₹2,299, 1000 for ₹3,999). `GET /billing/credits/packs`, `POST /billing/credits/order` (admins/owners: creates a Razorpay order), `POST /billing/credits/verify` (checks the checkout signature with our stored order id) and `POST /billing/razorpay/webhook` (`order.paid` / `payment.captured`, checked with `X-Razorpay-Signature`). Counting is once per order, so the browser and the webhook can both arrive. Paid credits add to the month they were paid in (`credit_purchases`, migration 0015). Off until `RAZORPAY_KEY_ID` + `RAZORPAY_KEY_SECRET` are set; the webhook also needs `RAZORPAY_WEBHOOK_SECRET` |
| `analysis` | **Call intelligence** (Phase 7): after a call ends, an AI model reads the transcript and fills in outcome, buying intent, sentiment, satisfaction, objections and a summary, each with quotes as evidence; people can correct any field; follow-up rules |

- **Shared helpers** (`app/common/`): email (`EMAIL_BACKEND=console` writes to the api log; `smtp` really sends, with any mail provider's `SMTP_*` details; test it with `python -m app.common.email you@example.com`), embeddings, LLM client, rate limiting, S3 storage, idempotency, phone number parsing, task enqueueing.
- **Core** (`app/core/`): settings, security (passwords, JWT), error format.
- **Database** (`app/database/`): models registry, session, **tenant context for RLS** (see section 10).

### 4.3 `worker` + `beat`: background jobs (`apps/worker`)

- **Tech:** Celery with Redis as the queue.
- **worker** = the employee who does jobs. **beat** = the alarm clock that creates jobs on a timer. There is **exactly one beat**.
- **Jobs** (`worker/tasks/`):

| Task file | Jobs | Triggered by |
|---|---|---|
| `campaigns.py` | `campaigns.dispatch`: pick due calls, run the compliance gate, dial | beat, **every 2 s** |
| `telephony.py` | `process_webhook` (retried up to 5 times on a database error), `start_recording`, `fetch_recording`, `purge_recordings` | api after a webhook |
| `telephony.py` | `telephony.reconcile`: fix stuck calls by asking Plivo the truth | beat, **every 60 s** |
| `telephony.py` | `telephony.repair`: redo work whose job message was lost (Redis restart, a crashed job): Plivo callbacks stored but never processed, recordings never copied, and calls still "on the phone" that lost their slot (they get an expired slot so `telephony.reconcile` settles them) | beat, **every 5 min** |
| `telephony.py` | `telephony.retention`: delete recordings older than 15 days (our file and Plivo's copy) and blank the words of calls older than 180 days; summaries stay | beat, **every hour** |
| `analysis.py` | `analysis.sweep`: find ended calls waiting in `analysis_queue` and send each to `analysis.analyse_call` (the AI reads the transcript) | beat, **every 10 s** |
| `deliveries.py` | `deliveries.sweep`: pick due webhook/Sheets deliveries from `delivery_queue` and send each with `deliveries.deliver` (signed; retried with backoff) | beat, **every 5 s** |
| `usage.py` | `usage.aggregate`: rebuild yesterday's and today's usage totals (`usage_daily`) for every org from calls and usage records | beat, **every 10 min** |
| `knowledge.py` | `knowledge.process_document`: extract text → chunk → embed → store | api after an upload |
| `contacts.py` | Import a CSV/Excel file of contacts | api after an upload |
| `ping.py` | `worker.ping`: heartbeat to prove the queue works | beat |

The worker reuses the api's code (models, services), so the logic is written once.

### 4.4 `voice-engine`: the live AI voice (`apps/voice-engine`)

- **Tech:** Python, FastAPI + **Pipecat** (a framework for real-time voice AI).
- **Port:** http://localhost:8001.
- **What it does:** **one AI conversation per answered call.** It receives the caller's audio from Plivo over a WebSocket, turns speech into text, asks the LLM what to say, turns the answer into speech, and streams it back.
- **Rule:** it **never touches the database**. It gets the agent's config and saves transcripts only through the api's `/internal/v1` endpoints (`api_client.py`).
- **Stateless between calls:** after a call ends, nothing is kept in memory.
- **Key files:**

| File | Job |
|---|---|
| `main.py` | App start, health/ready, WebSocket routes (`/ws/plivo`, browser test) |
| `plivo_stream.py` | Reads Plivo's "start" message, checks the per-call token |
| `conversation/session.py` | Builds and runs the Pipecat pipeline for one call |
| `conversation/providers.py`, `backends.py` | Creates STT / LLM / TTS services from config |
| `conversation/agent.py`, `control.py` | Disclosures, silence watchdog, max duration, ending the call |
| `conversation/tools.py` | Tools the AI can use (knowledge lookup, book slot, end call…) |
| `conversation/reporting.py` | Sends transcript, latency and usage to the api |
| `conversation/voice_language.py`, `phrases.py` | Language handling and fixed phrases |
| `delivery/` | **Streaming speech delivery**: cuts Claude's streamed reply into sentences (or phrases) for the voice, a last audio check before the phone line (drops old audio after an interruption, broken frames, too much audio), and per-stage timing with p50/p95/p99 in the call log. Settings `TTS_*`, see `docs/speech-delivery.md` |
| `speech/` | **Speech preparation**: makes each reply ready for the voice (₹5000 → "five thousand rupees", 10:30 AM → "ten thirty AM", acronyms, pronunciation dictionary). Only the voice hears the changed text; the transcript keeps the original |
| `sessions/registry.py` | Counts live calls, supports graceful shutdown (draining) |
| `web_serializer.py` | Lets the browser "Voice console" talk to the agent without a phone |

### 4.5 `migrate` and `minio-init`: one-time helpers

- `migrate` runs `alembic upgrade head` (creates/updates tables) **before** the api starts.
- `minio-init` creates the private storage bucket.

### 4.6 `packages/shared-schemas`

Small shared Python library used by all backend services: base settings, JSON logging, health check format, Sentry setup.

---

## 5. The supporting tools (database, Redis, storage)

| Tool | Local version | Production (Phase 10, AWS) | Used for |
|---|---|---|---|
| **PostgreSQL 17 + pgvector** | Docker container | AWS RDS | **All data** (source of truth) + knowledge embeddings (vector search) |
| **Redis 7** | Docker container | AWS ElastiCache | Celery job queue, cache (agent configs), rate limits, locks, concurrency counters |
| **MinIO** | Docker container (S3-compatible) | AWS S3 | Uploaded documents, contact import files, call recordings |
| `.env` file | local | AWS Secrets Manager | Passwords and API keys |

Switching from local to AWS is **only a configuration change** (URLs and keys), not code changes.

**Database tables** (created by migrations in `apps/api/migrations/versions/`):

| Migration | Adds |
|---|---|
| 0001 initial | Empty baseline + `pgcrypto` and `vector` extensions |
| 0002 auth_tenancy | users, organizations, organization_members, invitations, refresh_tokens, audit_logs, the `app_user` role, RLS |
| 0003 agents_knowledge | agents, agent_versions (immutable), knowledge_documents, knowledge_chunks (vectors) |
| 0004 contacts_compliance_campaigns | org_compliance_profiles, phone_numbers, contact_imports, contacts, contact_tags, contact_consent_records, campaigns, campaign_contacts, calls, call_events, suppression_list, dispatch_registry, call_slots, idempotency_keys |
| 0005 telephony | call_webhook_events, recordings, billing/hangup fields on calls |
| 0006 voice_engine | call_transcript_segments, call_turn_metrics, usage_records, followup_tasks |
| 0007 test_numbers | approved test phone numbers (with consent) |
| 0010 usage_billing_integrations | `plans` (trial/starter/growth), `subscriptions` (every org starts on Trial), `usage_daily`, `webhook_endpoints`, `integrations`, `outbound_deliveries` (the delivery log), `delivery_queue` (global, ids only) |
| 0009 dashboard | follow-up work fields (assigned_to, due_at, priority, notes, callback_at, callback_call_id), call-history indexes |
| 0011 instant_leads | `campaigns.kind` (`list` / `instant`), `instant_setups` (one per agent: rules, page content, slug, intake key), `instant_leads` (every lead and what happened), `instant_routes` (global, ids only: public page slug / intake key → org) |
| 0013 firebase_auth | `users.firebase_uid` (unique), `users.phone_e164` |
| 0014 instant_media | `instant_setups.media` (the lead page's logo and photo ids; files in object storage under `orgs/{org}/agents/{agent}/page-media/`) |
| 0015 credit_purchases | `credit_purchases` (credits bought with Razorpay, per org, RLS) and `payment_routes` (global, ids only: Razorpay order id → org, for the webhook) |
| 0016 platform_admin | the app may insert/update `plans`; `credit_packs` (global: packs on sale, empty = `CREDIT_PACKS`); `credit_purchases.amount_paise` may be 0 (free grants) |
| 0017 unlink_numbers | the app may delete `phone_numbers`; `campaigns.phone_number_id` is now SET NULL on delete (was RESTRICT), so a number can be unlinked |
| 0018 addons | `credit_purchases.kind`, `days`, `starts_at`, `ends_at` (monthly add-ons); `addon_prices` (global: price and days per add-on, seeded `inbound` ₹999 / 30 days) |
| 0019 appointments | `appointments` (bookings and blocked time, per org, RLS) |
| 0021 plans_limits_retention | Free plan (1 agent, 10 credits); `subscriptions.paid_until/free_credits`, `users.free_trial_used_at`, `organizations.max_agents`, `calls.reserved_s`; recordings kept 15 days |
| 0022 admin_set_credits | `credit_purchases.credits` may be below 0 for pack `admin_set` (the Vakta admin lowered a business's credits) |
| 0020 platform_settings | `platform_settings` (global: the speech and AI models the platform admin chose for everyone) |
| 0012 inbound_calls | `phone_numbers.inbound_agent_id`; `inbound_routes` (global, ids only: our number → org and phone number) |
| 0008 call_intelligence | call_analytics (one AI analysis per call), call_analytics_corrections (append-only human fixes), analysis_queue (global, ids only, like dispatch_registry), follow-up kind `callback` |

Full table details: `docs/data-model.md`.

---

## 6. Outside companies we use

| Service | What for | Key in `.env` |
|---|---|---|
| **Plivo** | Making real phone calls in India, live audio streaming, recordings | `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN` |
| **Sarvam AI** | Speech-to-text (`saaras:v4`) and text-to-speech (`bulbul:v4-flash`) for Indian languages; also the backup LLM (`sarvam-105b`) if Claude is down | `SARVAM_API_KEY` |
| **Anthropic Claude** (Haiku 5.5) | The LLM brain: the agent's replies during calls and in the test console | `ANTHROPIC_API_KEY` |
| **Anthropic Claude** (Opus 5.5 by default; Sonnet 5.5 here) | Phase 7 call analysis after each call (JSON with a fixed shape). Change with `ANALYSIS_MODEL`, or per business with `analysis_model` in its settings | `ANTHROPIC_API_KEY`, `ANALYSIS_MODEL` |
| **OpenAI** (`text-embedding-3-small`) | Turning knowledge text into vectors for search | `OPENAI_API_KEY` |
| **Meta WhatsApp Cloud API**, **Slack**, **HubSpot** | Optional, connected by each business with its own account and key on the Integrations page (`docs/integrations.md`) | none in `.env`; keys are stored encrypted per business |
| **Google** (Sheets API, Calendar API, OAuth) | Phase 9: adds a row per analysed call to a spreadsheet the org connects. Also copies bookings to Google Calendar. Each business pastes its own client ID and secret on the Integrations page (`docs/integrations.md`) | only `GOOGLE_OAUTH_REDIRECT_URL`; the keys are stored encrypted per business |
| **Google Firebase Authentication** | Sign-in for web-next: Google, phone SMS code, email link, email + password. Optional: off until the keys are set. Free for these methods except SMS (Firebase charges per SMS after the free amount) | `FIREBASE_PROJECT_ID`, `FIREBASE_WEB_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_WEB_APP_ID` |
| **Razorpay** | Selling credits (UPI, cards, net banking). Optional: off until the keys are set. Use **test keys** (`rzp_test_…`) while developing. Webhook URL: `{PUBLIC_API_URL}/api/v1/billing/razorpay/webhook` with events `order.paid` and `payment.captured` | `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `CREDIT_PACKS` (only the starting list: packs saved in Vakta admin win) |
| **ngrok** | Gives your laptop a public URL so Plivo can reach it locally | `make tunnel`, `NGROK_API_DOMAIN` (fixed address) |
| Sentry (optional) | Error tracking | `SENTRY_DSN` |

Why these vendors: `docs/decisions/0001-voice-vendors.md` (benchmark in Phase 0.5).
Every variable is explained in `.env.example`.
