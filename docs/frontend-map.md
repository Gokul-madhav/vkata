# Frontend map

Status: Phase 0 draft · 2026-11-25 · Phase 2 pages built (2026-11-29). Phase 3 pages built (2026-11-29): `/agents`, `/agents/new` (6-step wizard), `/agents/:id` (tabs incl. Knowledge and Versions), `/agents/:id/test` (text test console), `/knowledge`; voice/phone test buttons wait for Phase 5/6. Phase 4 pages built (2026-11-30): `/contacts`, `/contacts/:id`, `/contacts/import` (upload → match columns → check and import → done), `/campaigns`, `/campaigns/new` and `/campaigns/:id/edit` (one form, draft only), `/campaigns/:id` (readiness/preflight, launch, pause/resume/stop, progress, polling every 3 s while live), `/settings/compliance` (profile, calling numbers, do-not-call list). Onboarding compliance steps and the live call list (WebSocket) are not built. Phase 5 added no pages: calls, recordings and the test call are API-only until the call pages (Phase 7). React 19 + Vite + TypeScript + Tailwind. Data layer: TanStack Query over a hand-written typed client (`src/api/*`; an OpenAPI-generated client can replace it later). Routing: React Router 7. Forms: plain React state so far (react-hook-form + zod when forms grow, ADR 0005 #19). Charts: Recharts.

## Navigation (sidebar)

Overview · AI Agents · Knowledge Base · Contacts · Campaigns · Calls · Follow-ups · Analytics · Integrations · Billing · Settings

The org switcher and user menu sit in the top bar. Items hidden by role are not rendered (the server still enforces RBAC).

## Routes

| Route | Page | Main components | Min role | Phase |
|---|---|---|---|---|
| /login | Login | AuthCard, PasswordField | public | 2 |
| /register | Register | AuthCard, PasswordStrength | public | 2 |
| /verify-email | Verify email | StatusPanel | public | 2 |
| /forgot-password, /reset-password | Password recovery | AuthCard | public | 2 |
| /invite#token=… | Accept invitation | preview, then sign in / sign up and accept | public → authed | 2 |
| /onboarding | Onboarding | Stepper: Org → Compliance profile (KYC, A2P, DLT, BFSI) → Phone numbers → First agent | owner | 2/4 |
| / | Overview dashboard | StatTiles, TrendChart, ActiveCampaigns, FollowupsDue | viewer | 8 |
| /agents | Agent list | DataTable, StatusBadge | viewer | 3 |
| /agents/new | Agent wizard | Stepper: Basics → Persona → Language & Voice → Conversation rules → Knowledge → Review | manager | 3 |
| /agents/:id | Agent config | Tabs: Overview, Persona, Voice, Rules, Knowledge, Compliance lines, Providers, Versions | viewer | 3 |
| /agents/:id/test | Test console | ChatPane (text), BrowserCallPanel (voice), PhoneTestDialog, RetrievedChunks | manager | 3/6 |
| /knowledge | Knowledge base | DocTable, UploadDropzone, FaqEditor, ProcessingStatus | viewer | 3 |
| /contacts | Contact list | DataTable, FilterBar, TagPicker, BulkActions | agent | 4 |
| /contacts/:id | Contact detail | ProfileCard, ConsentList, Timeline, SuppressToggle | agent | 4 |
| /contacts/import | Import wizard | Upload → ColumnMapper → PreviewTable (row errors) → ConsentDefaults → Confirm → ResultSummary | manager | 4 |
| /campaigns | Campaign list | DataTable, StatusBadge, ProgressBar | viewer | 4 |
| /campaigns/new | Campaign wizard | Stepper: Agent version → Contacts → Category & numbers → Schedule & window → Limits & retries → Compliance preview → Launch | manager | 4 |
| /campaigns/:id | Campaign detail / live view | ProgressCounters, LiveCallList (WS), BlockedReasonsTable, ActionBar | viewer | 4/8 |
| /calls | Call history | DataTable (server-side), FilterBar (date, campaign, agent, outcome, intent, sentiment, status) | viewer | 8 |
| /calls/:id | Call detail | CallHeader, StatusTimeline, AudioPlayer, SyncedTranscript, AnalysisPanel (evidence, confidence), CorrectionDrawer | viewer | 8 |
| /followups | Follow-ups | Kanban/List toggle, AssigneePicker, DueDatePicker, CallbackDialog | agent | 8 |
| /analytics | Analytics | FilterBar, StatTiles, Distribution charts, Trend charts, Latency p50/p95, Cost per call | viewer | 8 |
| /integrations | Integrations | WebhookEndpoints, DeliveryLog, ConnectorCards | admin | 9 |
| /billing | Billing & usage | PlanCard, UsageMeters, UsageTable | owner/admin | 9 |
| /settings/org | Org settings | General, Retention, Calling defaults | admin | 2 |
| /settings/team | Team | MembersTable, InviteDialog, RoleSelect | admin | 2 |
| /settings/compliance | Compliance settings | ComplianceProfileForm, PhoneNumbers, SuppressionList | admin | 4 |
| /status | System status (dev) | HealthCards (api, voice-engine) | public | 1 |

## Shared UI kit (`components/ui/`)

Primitives: Button, IconButton, Input, Textarea, Select, Combobox, Checkbox, Switch, RadioGroup, Slider, DatePicker, TimeRangePicker, FileDropzone, Badge, StatusBadge, Avatar, Tooltip, Popover, DropdownMenu, Dialog, ConfirmDialog, Drawer, Tabs, Stepper, Card, StatTile, Skeleton, Spinner, EmptyState, ErrorState, Toast/Toaster, Banner, DataTable (search, sort, filter, pagination, column visibility), FilterBar, Pagination, CodeBlock, CopyField, AudioPlayer, ChartFrame (tokens-aware Recharts wrapper).

Built on **Radix UI** primitives for accessibility (focus management, ARIA) and styled with Tailwind + CSS variable design tokens.

## Design tokens

Colors (`--bg`, `--surface`, `--text`, `--muted`, `--border`, `--primary`, `--success`, `--warning`, `--danger`, chart series), radius, spacing, and typography are defined as CSS variables on `:root` and `[data-theme=dark]`. Tailwind's theme maps to these variables. The theme follows the system preference with a manual override persisted per user.

## UX rules

- Every data view has loading (skeleton), empty (with a primary action), error (retry), and success states.
- Destructive actions use ConfirmDialog. Long-running actions (import, start campaign) show progress and a toast.
- AI analysis is always labelled **"AI estimate"**, with the confidence and evidence quotes shown, and corrections are visibly distinct.
- No decorative or non-functional controls. Exception (your request, 2026-12-02): every planned screen is in the sidebar with a "P<n>" tag and opens an "arrives in Phase N" page; `src/app/phases.ts` is the single list of phases and their status, shown at `/phases` (Test by phase). `/calls` and `/calls/:id` (test call, history, status history, webhooks, recordings, transcript, latency) were added 2026-12-02 on top of the Phase 5/6 API.
- Compliance blocks always show the **reason**, for example "Consent expired 2026-10-01".
