/**
 * The build plan, phase by phase (docs/PHASE_PROMPTS.md, docs/progress.md).
 * Drives the "Test by phase" page, the phase tags in the sidebar and the
 * "arrives in Phase N" placeholders for screens that are not built yet.
 * Update `status` here when a phase ships.
 */

export type PhaseStatus = "done" | "awaiting_approval" | "in_progress" | "planned";

export interface PhaseCheck {
  /** What to try. */
  text: string;
  /** Where to try it in the app, when there is a screen for it. */
  to?: string;
}

export interface Phase {
  id: string;
  name: string;
  status: PhaseStatus;
  summary: string;
  checks: PhaseCheck[];
}

export const PHASE_STATUS_LABELS: Record<PhaseStatus, string> = {
  done: "Done",
  awaiting_approval: "Awaiting your approval",
  in_progress: "In progress",
  planned: "Not started",
};

export const PHASES: Phase[] = [
  {
    id: "0",
    name: "Discovery and architecture",
    status: "done",
    summary: "Documents only: architecture, data model, compliance research, AWS plan.",
    checks: [{ text: "Read docs/architecture.md, docs/compliance.md and docs/risks.md in the repo." }],
  },
  {
    id: "0.5",
    name: "Voice spike",
    status: "done",
    summary: "Throwaway Plivo + Pipecat benchmark that picked the voice vendors (ADR 0001).",
    checks: [{ text: "Results and latency numbers are in docs/decisions/0001-voice-vendors.md." }],
  },
  {
    id: "1",
    name: "Foundation",
    status: "done",
    summary: "Monorepo, Docker stack, health checks, CI, status page.",
    checks: [{ text: "API and voice-engine both show Healthy.", to: "/status" }],
  },
  {
    id: "2",
    name: "Auth, organisations, team",
    status: "done",
    summary: "Sign up, email verification, roles, invitations, organisation settings, audit log.",
    checks: [
      { text: "Invite a teammate, then accept the link in a private window (link is in `make logs S=api`).", to: "/settings/team" },
      { text: "Change the organisation name and time zone.", to: "/settings/org" },
      { text: "Switch organisation from the selector at the top of the sidebar." },
    ],
  },
  {
    id: "3",
    name: "AI agents and knowledge",
    status: "done",
    summary: "Agent wizard, versions and publishing, knowledge documents and FAQs, text test console.",
    checks: [
      { text: "Create an agent with the wizard and publish it.", to: "/agents/new" },
      { text: "Upload a document or add an FAQ; it should become Ready.", to: "/knowledge" },
      { text: "Open an agent → Test console: chat and see which knowledge was used.", to: "/agents" },
    ],
  },
  {
    id: "4",
    name: "Contacts, compliance, campaigns",
    status: "done",
    summary: "Contacts with consent, CSV/Excel import, TRAI compliance gate, campaigns and dispatcher.",
    checks: [
      { text: "Fill KYC, A2P and DLT; add a calling number.", to: "/settings/compliance" },
      { text: "Import contacts from CSV/Excel, or add one and record consent.", to: "/contacts" },
      { text: "Create a campaign, start it and watch progress (fake calls unless Plivo is on).", to: "/campaigns" },
    ],
  },
  {
    id: "5",
    name: "Telephony (Plivo)",
    status: "done",
    summary: "Real outbound calls through Plivo: signed webhooks, call state machine, recordings.",
    checks: [
      { text: "Add a test number (with the person's consent) and place a test call.", to: "/calls" },
      { text: "Open the call: status history, webhooks (signature valid), recording, cost.", to: "/calls" },
    ],
  },
  {
    id: "6",
    name: "Voice engine (live conversation)",
    status: "done",
    summary: "Pipecat conversation on the call: speech-to-text, LLM, voice, tools, transcripts, latency.",
    checks: [
      { text: "Agent → Test console → voice test in the browser.", to: "/agents" },
      { text: "After a real call: transcript and per-turn latency on the call page.", to: "/calls" },
    ],
  },
  {
    id: "7",
    name: "Call intelligence",
    status: "done",
    summary: "AI analysis of every completed call (outcome, intent, sentiment, evidence) and human corrections.",
    checks: [
      { text: "Open an ended call: the Call analysis card shows outcome, intent, sentiment and quotes.", to: "/calls" },
      { text: "Click Correct on a field: your value is shown, the AI value is kept beside it.", to: "/calls" },
      { text: "A callback or information request creates a follow-up on the call.", to: "/calls" },
    ],
  },
  {
    id: "8",
    name: "Dashboard and analytics",
    status: "done",
    summary: "Overview dashboard, call history filters, recording player, analytics charts, live campaign view, follow-ups.",
    checks: [
      { text: "Home: last-30-days numbers, calls per day, outcomes, follow-ups due.", to: "/" },
      { text: "Calls: search, filters, sort and pages; open a call for contact, campaign, agent and synced transcript.", to: "/calls" },
      { text: "Analytics: filters, trend, intent/sentiment/satisfaction, campaign and agent tables.", to: "/analytics" },
      { text: "Follow-ups: assign, due date, priority, schedule a callback.", to: "/followups" },
      { text: "Running campaign: the Live calls card updates by itself.", to: "/campaigns" },
    ],
  },
  {
    id: "9",
    name: "Usage, billing, integrations",
    status: "done",
    summary: "Usage metering and plan limits, billing, outbound webhooks and one CRM/Sheets integration.",
    checks: [
      { text: "Billing & usage: plan, minutes/agents/seats meters, usage per metric, minutes per day.", to: "/billing" },
      { text: "Integrations: add a webhook endpoint (e.g. webhook.site), copy the secret, send a test event.", to: "/integrations" },
      { text: "Place a test call: the delivery log shows call.completed and call.analyzed; replay one.", to: "/integrations" },
      { text: "Google Sheets: paste your Google client ID and secret, connect, then check a row per analysed call.", to: "/integrations" },
    ],
  },
  {
    id: "gate",
    name: "Local release gate",
    status: "awaiting_approval",
    summary: "End-to-end proof on your machine before any AWS work. Results: docs/local-release-report.md.",
    checks: [
      { text: "Read docs/local-release-report.md: what passed, what is still open, and your list before the first customer." },
      { text: "Add credits to the Sarvam account, then make one test call to your own phone." },
    ],
  },
  {
    id: "10",
    name: "Hardening and AWS",
    status: "awaiting_approval",
    summary: "Hardening is done and the deployment files are ready. Nothing is on AWS yet: it needs your account, domain and a yes to the cost.",
    checks: [{ text: "Read docs/aws.md (cost) and docs/runbooks/deploy.md (steps)." }],
  },
  {
    id: "11",
    name: "Benchmark audit and new UI shell",
    status: "awaiting_approval",
    summary:
      "Gap table against a competitor feature checklist, Vakta brand direction, and a new web app (web-next) on port 5174 rebuilt on a component kit.",
    checks: [
      { text: "Read docs/benchmark/gap-analysis.md: every feature marked HAVE, HAVE-WEAKER, MISSING or AHEAD." },
      { text: "Brand: direction A \"Ink & Peacock\" chosen (docs/ui/brand.md)." },
      { text: "Open the new app at localhost:5174: sign in, Overview with your numbers, Ctrl+K palette, language and theme switch, collapse the sidebar." },
      { text: "Open the Component kit page in the new app (Platform → Component kit, platform admin only) in light and dark." },
      { text: "Every screen now runs in the new app: calls (filters, saved views, drawer), agents (wizard, editor, versions, test console), knowledge, contacts and import, campaigns (wizard, launch, live), follow-ups (list and board), analytics, integrations, billing, team, organization, compliance, sign-up, password reset, invites, status, this page." },
      { text: "Switch the new app to Telugu and Hindi: menus, common words, statuses and page titles are translated; detailed help text still shows in English (needs translation + native review)." },
    ],
  },
  {
    id: "12",
    name: "Feature parity and beyond",
    status: "planned",
    summary:
      "Guided onboarding, describe-to-agent builder, script assistant with diffs, instant leads, typed capture fields, actions, voice library, browser test calls, inbound, numbers, wallet.",
    checks: [],
  },
  {
    id: "13",
    name: "Call tone and agent performance engine",
    status: "planned",
    summary:
      "Customer tone per turn and per call, agent scorecard with evidence, version A/B compare. Tone is off by default until the legal position is confirmed.",
    checks: [],
  },
  {
    id: "14",
    name: "Tone and performance screens, coaching",
    status: "planned",
    summary: "Tone band on the call page, Performance page, version compare, coaching suggestions as draft diffs.",
    checks: [],
  },
  {
    id: "15",
    name: "Switch to the new UI and deploy",
    status: "planned",
    summary: "web-next replaces the old web app; deployed at app.vakta through the Phase 10 pipeline.",
    checks: [],
  },
];

export function phase(id: string): Phase {
  const p = PHASES.find((x) => x.id === id);
  if (!p) throw new Error(`Unknown phase ${id}`);
  return p;
}

export function phaseLabel(id: string): string {
  return id === "gate" ? "Release gate" : `Phase ${id}`;
}
