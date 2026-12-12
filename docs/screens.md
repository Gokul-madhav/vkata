# vkata screens and how they connect

A list of every screen in the web app (`apps/web-next`, http://localhost:5174), and a map
of which screen leads to which. Use it as the starting point for wireframes and redesign.

> The old web app (`apps/web`) is being replaced by `web-next`, so it is not listed here.
> Source of truth for the addresses: `apps/web-next/src/app/router.tsx` and
> `apps/web-next/src/app/nav.ts` (sidebar).

---

## 1. All screens

### A. Getting in (no sidebar)

| # | Screen | Address | What it does |
|---|---|---|---|
| 1 | Login | `/login` | Sign in with email and password |
| 2 | Register | `/register` | Create an account |
| 3 | Forgot password | `/forgot-password` | Ask for a password reset link |
| 4 | Reset password | `/reset-password` | Set a new password (from the email link) |
| 5 | Verify email | `/verify-email` | Confirm the email address (from the email link) |
| 6 | Accept invite | `/invite` | A team member joins from an invite link |
| 7 | Onboarding | `/onboarding` | First-time setup of the business / organisation |

### B. Main app (sidebar layout)

| # | Screen | Address | What it does |
|---|---|---|---|
| 8 | **Overview (home)** | `/` | Dashboard + "Build with AI" agent builder box at the top |
| 9 | Build agent | `/agents/build` | Brief, then 5 quick questions, then a draft agent |
| 10 | Agents list | `/agents` | All agents |
| 11 | New agent wizard | `/agents/new` | Create an agent step by step, without AI |
| 12 | **Agent page** | `/agents/:id` | Edit one agent (tabs below), AI assistant panel, voice test console |
| 13 | Knowledge | `/knowledge` | Documents agents can answer from |
| 14 | Contacts list | `/contacts` | All leads / customers |
| 15 | Import contacts | `/contacts/import` | Upload a CSV / Excel file |
| 16 | Contact detail | `/contacts/:id` | One person: details, consent, call history |
| 17 | Campaigns list | `/campaigns` | All calling campaigns |
| 18 | New / edit campaign | `/campaigns/new`, `/campaigns/:id/edit` | Agent, contacts, schedule, limits |
| 19 | Campaign detail | `/campaigns/:id` | Progress, live calls, results |
| 20 | Calls list | `/calls` | Every call, with filters (opens a call in a side panel) |
| 21 | **Call detail** | `/calls/:id` | Recording, transcript, captured details, end reason |
| 22 | Follow-ups | `/followups` | Callbacks and next steps the agents agreed |
| 23 | Analytics | `/analytics` | Charts: calls, outcomes, conversions |

**Agent page tabs** (`/agents/:id?tab=...`):

| Tab | What it holds |
|---|---|
| Overview | Name, description, objective, status, publish |
| Call flow | Steps (instructions, example line, move-on rule) and fields to capture |
| Persona | Personality, speaking style, business info |
| Language & voice | Four blocks: language cards (name in its own script, tick to add, its voice, which one starts the call) · greeting with a live preview and "insert contact name" · how it sounds (speed slider, phone audio format) · background sound tiles with a volume slider |
| Rules | Conversation rules, objection handling, closing, end-call conditions |
| Compliance | AI and recording disclosure lines |
| Providers | Speech-to-text, AI model, voice provider choices |
| Knowledge | Documents for this agent |

### C. Settings (sidebar: Workspace)

| # | Screen | Address | What it does |
|---|---|---|---|
| 24 | Integrations | `/integrations` | Connect outside tools |
| 25 | Billing | `/billing` | Plan, usage, invoices |
| 26 | Team | `/settings/team` | Members, roles, invites |
| 27 | Organisation | `/settings/org` | Business details |
| 28 | Compliance | `/settings/compliance` | DND / opt-out rules, calling hours |

### D. Internal (probably not part of the redesign)

| # | Screen | Address | What it does |
|---|---|---|---|
| 29 | Status | `/status` | Service health |
| 30 | Phases | `/phases` | Build progress of the project |
| 31 | UI kit | `/kit` | Showcase of buttons, inputs and other parts |
| 32 | Not found | any unknown address | "Page not found", link back home |

### E. Shared parts (on every screen; design these first)

- **Shell**: sidebar (groups below) + top bar
- **Command palette** (Ctrl+K search)
- **Dialogs** (pop-ups) and **drawers** (side panels)

---

## 2. Sidebar (always available inside the app)

```
Agents
├── Your agents          /agents
└── Knowledge            /knowledge
Results
├── Overview             /
├── Calls                /calls
├── Follow-ups           /followups
└── Analytics            /analytics
Calling
├── Campaigns            /campaigns
└── Contacts             /contacts
Workspace
├── Integrations         /integrations
├── Billing              /billing
├── Team                 /settings/team
├── Organisation         /settings/org
├── Compliance           /settings/compliance
└── UI kit               /kit
```

---

## 3. Tree map: which screen goes to which

Arrows are the buttons and links on each screen (not the sidebar, which reaches every
main screen from anywhere).

```
START
│
├── Login (/login)
│   ├── "Forgot password?" ──────────► Forgot password ──(email link)──► Reset password ──► Login
│   ├── "Create account" ────────────► Register ──(email link)──► Verify email
│   └── signed in ───────────────────► Overview (/)   (first time: ► Onboarding ► Overview)
│
├── Invite email link ───────────────► Accept invite ──► Overview
│
└── Overview (/)  ◄── home of the app
    ├── "Build with AI" box ─────────► Build agent (/agents/build)
    │                                   ├── done ──► Agent page (tab: Call flow)
    │                                   └── "Create manually" ──► New agent wizard
    │
    ├── Agents list (/agents)
    │   ├── "New agent" ─────────────► New agent wizard (/agents/new)
    │   │                               └── created ──► Agent page (tab: Knowledge)
    │   └── click an agent ──────────► Agent page (/agents/:id)
    │                                   ├── tabs: Overview · Call flow · Persona · Language & voice
    │                                   │         · Rules · Compliance · Providers · Knowledge
    │                                   ├── voice test console ──► test call ──► Call detail
    │                                   └── delete / back ──► Agents list
    │
    ├── Knowledge (/knowledge)
    │   └── "New agent" ─────────────► New agent wizard
    │
    ├── Contacts list (/contacts)
    │   ├── "Import" ────────────────► Import contacts (/contacts/import) ──► Contacts list
    │   └── click a contact ─────────► Contact detail (/contacts/:id)
    │                                   └── delete / back ──► Contacts list
    │
    ├── Campaigns list (/campaigns)
    │   ├── "New campaign" ──────────► New campaign (/campaigns/new) ──► Campaign detail
    │   └── click a campaign ────────► Campaign detail (/campaigns/:id)
    │                                   ├── "Edit" ──► Edit campaign ──► Campaign detail
    │                                   ├── "Duplicate" ──► Campaign detail (the copy)
    │                                   ├── click a call ──► Call detail
    │                                   └── delete / back ──► Campaigns list
    │
    ├── Calls list (/calls)
    │   ├── click a call ────────────► call side panel ──► Call detail (/calls/:id)
    │   └── campaign name ───────────► Campaign detail
    │
    ├── Call detail (/calls/:id)
    │   ├── agent name ──────────────► Agent page
    │   ├── campaign name ───────────► Campaign detail
    │   ├── contact name ────────────► Contact detail
    │   └── back ────────────────────► Calls list
    │
    ├── Follow-ups (/followups)
    │   └── click a follow-up ───────► Call detail
    │
    ├── Analytics (/analytics)
    │   ├── click an agent/campaign ─► Agent page / Campaign detail
    │   └── click a number ──────────► Calls list (filtered)
    │
    ├── Settings: Integrations · Billing · Team · Organisation · Compliance
    │   (top bar usage/plan badge ──► Billing)
    │
    └── any unknown address ─────────► Not found ──► Overview
```

### The same map as a diagram

GitHub and most Markdown viewers draw this automatically.

```mermaid
flowchart TD
    Login --> ForgotPassword --> ResetPassword --> Login
    Login --> Register --> VerifyEmail
    Login --> Onboarding --> Overview
    Login --> Overview
    Invite[Accept invite] --> Overview

    Overview --> BuildAgent[Build agent]
    BuildAgent --> AgentPage[Agent page]
    BuildAgent --> NewAgent[New agent wizard]

    Overview --> Agents[Agents list]
    Agents --> NewAgent --> AgentPage
    Agents --> AgentPage
    AgentPage -->|test call| CallDetail[Call detail]
    Knowledge --> NewAgent

    Overview --> Contacts[Contacts list]
    Contacts --> Import[Import contacts] --> Contacts
    Contacts --> ContactDetail[Contact detail]

    Overview --> Campaigns[Campaigns list]
    Campaigns --> CampaignForm[New / edit campaign] --> CampaignDetail[Campaign detail]
    Campaigns --> CampaignDetail
    CampaignDetail --> CampaignForm
    CampaignDetail --> CallDetail

    Overview --> Calls[Calls list]
    Calls --> CallDetail
    Calls --> CampaignDetail
    CallDetail --> AgentPage
    CallDetail --> CampaignDetail
    CallDetail --> ContactDetail

    Overview --> FollowUps[Follow-ups] --> CallDetail
    Overview --> Analytics
    Analytics --> AgentPage
    Analytics --> CampaignDetail
    Analytics --> Calls

    Overview --> Settings[Integrations / Billing / Team / Organisation / Compliance]
```

---

## 4. Suggested order for wireframes

Follows a new customer from sign-up to the first campaign result:

1. Shell (sidebar + top bar), dialogs, drawers
2. Login, Register, Onboarding
3. Overview (home + builder box)
4. Build agent
5. **Agent page** (the biggest screen: all 8 tabs + test console)
6. Contacts list and Import contacts
7. New campaign form, then Campaign detail
8. Calls list and **Call detail**
9. Follow-ups and Analytics
10. Settings screens
