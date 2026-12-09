# Outpero feature inventory (benchmark input for Phase 11)

Copied from `PHASE_PROMPTS_UI_AND_PERFORMANCE.md` sections A and B on 2026-12-03. Outpero is a **feature checklist only**: never copy its visual design, colours, logo, illustrations, copy text, product names or voice names.

## A. Outpero feature inventory (from screenshots)

| # | Area | What Outpero has |
|---|---|---|
| 1 | Account setup | 3 fields: name, business name, mobile (+91); "never for marketing" note |
| 2 | First-run choice | "Guide me step by step" vs "I've done this before → Hire now"; "nothing calls a real customer until you say so" |
| 3 | Guided tour | 8-step spotlight tour of sidebar + home; "Take the tour" in top bar; per-page tours (agent page has its own 8 steps) |
| 4 | Setup checklist | Floating progress ring (1/6, 2/6) + bottom bar "Step 3 of 6 — Test call, then publish → Do it" |
| 5 | App shell | Sidebar groups: AI Employees (Your team, Hire), Results (Leads, Conversations, Performance), Calling (Campaigns, Instant leads, Incoming calls), Workspace (Numbers & channels); org switcher; ⌘K search; collapse sidebar; "Prefer the old look? Open the old app" |
| 6 | Top bar | Live "0 on calls · 0.0/min", Take the tour, docs, dark mode, notifications (badge) |
| 7 | Credits | Sidebar card: balance + "≈ 7–10 min of calls" + Add credits; prepaid, per-minute |
| 8 | Floating helpers | Support button + AI assistant button |
| 9 | Home = agent builder | Big prompt box "What should your first AI employee do?" + language picker (English/Telugu…) + "Natural spoken" toggle + mic dictation + Templates button |
| 10 | Mode | Instant (call new leads in seconds) / Bulk (list) / Inbound (answer calls) |
| 11 | Templates | Industry cards with images: BFSI, Real estate, Coaching & tuition, more |
| 12 | Builder wizard | 5 steps, skippable, "Skip all and build": next action (meeting/callback/info/visit/other) → fields to collect (auto-suggested chips + custom) → objection reply for "too expensive" → never-say rules (chips + free text) → Build |
| 13 | Build progress | "Reading your brief → details → planning the call → choosing a voice" |
| 14 | Agent header | Name, Draft badge, role, mode, voice + language, credits used; Published toggle; View results, Rehearse, Test call, Publish, ⋯ |
| 15 | Agent tabs | Overview, Instant, Call script, Training, Actions, Outcomes, Voice, Settings |
| 16 | Call script | Opening line spoken word-for-word (native script, variables like {Lead Name}), numbered steps, char counter 2,430/40,000, "Telugu enhance", copy/paste, strictness (Flexible…), pre-call variables |
| 17 | Voice/text script editor | Assistant panel: tap mic and say a change, or type; suggestion links; Update script; undo |
| 18 | Instant tab | "Needs a phone number" banner + Get a number; lead sources (ads, forms, CRM); lead activity + "Call a number"; calling rules: wait-before-calling seconds, calling window (India time), outside-hours behaviour (Call later / Hold / Don't call), retries if no answer, calling days Mon–Sun |
| 19 | Training | "Tell it something" by text, photo or voice note (priced per teach); knowledge list split into Facts / Rules with search + filter; "Try it (text)" chat (₹0.20/msg); shows what callers asked that it couldn't answer |
| 20 | Actions | API actions master switch; WhatsApp via Interakt, AiSensy, Meta Cloud API, other; Google Calendar booking; Custom API; saved credentials |
| 21 | Outcomes | Editable label definitions (Qualified, Interested, Callback, Not interested); capture fields table (all free text); post-call webhooks (every call / filter) |
| 22 | Voice | Primary language + also-speaks (English, Hindi, Tamil, Kannada, Malayalam, Marathi); voice library with search, language/mood/gender filters, premium (₹6.8/min) vs standard (₹5/min), play samples, favourites; ambient background sound (office, call centre, café, quiet room, retail…) |
| 23 | Test call | Pre-call modal: it's an AI, knows only what you told it, version one; must tick "I understand"; rings your phone; uses credits |
| 24 | Leads & Results | KPI tiles (total, qualified…), search incl. captured info, filters (channel, employee, source, date), group by interest level (kanban columns), lead cards with captured chips + hot 🔥 |
| 25 | Lead drawer | Calls, talk time, credits, channels; known info grid; notes; call history with summary + extracted chips; Call back |
| 26 | Instant leads page | Tabs Activity / Analytics / Queue / Sources; hot leads "follow up now"; lead call log table with filters, column chooser, export; Send a test lead; Connect a source |
| 27 | Call drawer | Recording player + download; source, handled-by; summary; insights: talk ratio (by lines), recommended next step; extracted details; Call back, Add note, Share summary; outcome editable via dropdown |

**Not seen yet (no screenshots):** Overview/Settings agent tabs, Rehearse, Conversations, Performance, Campaigns, Incoming calls, Numbers & channels, billing/credits purchase, org settings/team. Phase 11 must design these from Vakta's own spec, not guess Outpero's.

**Weak spots in Outpero worth beating (visible in screenshots):**
- Captured fields are all free text; meeting time shows raw ISO `2026-12-04T14:00:00`, budget has no currency.
- Talk ratio is measured "by lines spoken", not time; no tone, no sentiment trend, no evidence quotes, no confidence.
- No visible transcript synced to audio in the call drawer (only summary + recording).
- Draft/Publish only — no version history, diff or rollback visible.
- Knowledge is facts/rules snippets — no document upload with citations.
- Test calls cost credits and need your phone.
- Compliance only as calling window; no consent/DND/opt-out/number-series visibility.
- Outcome definitions are long prose prompts users must edit.

---

## B. How Vakta surpasses it (design targets)

1. **Trust & compliance built in:** every lead shows consent status + expiry, DND, opt-out; campaign start shows a pre-flight checklist (KYC, A2P declaration, number series, calling window) with reasons why a contact is blocked.
2. **Better call review:** transcript synced to recording (click to seek), tone timeline, evidence quotes with confidence, human corrections, audit of who listened.
3. **Agent performance + tone** (Phases 13–14): scorecard per call, version A/B compare, coaching suggestions.
4. **Versioning:** version history, side-by-side diff, rollback, "which version handled this call".
5. **Real knowledge base:** PDFs/DOCX/URLs + facts/rules + "questions it couldn't answer" inbox → one click to teach; answers cite the source.
6. **Free browser test call** (WebRTC) + phone test call; rehearse with simulated customer personas (angry, price-sensitive, Telugu–English mix).
7. **Typed capture fields:** text, number, currency (₹), date/time, phone, email, choice list, yes/no — validated and formatted in the UI; usable in filters and exports.
8. **Code-mixed language** as a first-class option (Telugu–English, Hindi–English), plus UI available in English, Telugu and Hindi.
9. **Script editor with preview:** voice or text change request → shows a diff of the script before applying, not just undo.
10. **Transparent cost:** per call breakdown (telephony, STT, LLM, TTS) and projected cost before starting a campaign.
11. **Live operations:** campaign live view with concurrency, queue, hang-up reasons, pause/stop.
12. **Faster & accessible:** keyboard-first, ⌘K actions (not just search), WCAG AA, works on mobile for managers checking leads.

---
