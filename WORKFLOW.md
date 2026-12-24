# vkata: how the whole project works

> **What this file is:** a short map of the project guide. The full guide is split into small files in `docs/workflow/`, so you only open the part you need.
> **Last updated:** 2026-12-25 (whole application checked, about 30 fixes; warmer, shorter talk, prompt template v9; 11 languages: Bengali, Marathi, Gujarati, Punjabi and Odia added; 39 new voices; final version loaded on the local app, database at 0026; an offer is said only for what the caller asked; webhooks and app connections need a confirmed email; last round of judge fixes: facts found in every language, safer email confirmation, customers can cancel a booking; third round of tester fixes: complete deleting, a second worker for long jobs, alarm emails, campaign results, backup every 6 hours, clearer phone pages; the clock no longer freezes; second round of tester fixes: reply language decided in code, reasons for rejections, follow-ups by hand, why campaign people wait; fixes from three testers: deleted contacts never rung, true call time on lead pages, languages, emails about approvals; go-live fixes: roles in the website, alarm address `/health/all`, Razorpay refunds, main path in Telugu and Hindi; release gate done and Phase 10 files ready, not deployed; the new web app is the only website; faster replies; instant leads ring any number that ticked consent; agents stay in the call's language when the caller only says a few English words; browser voice test works in web-next; customers can book from a shared booking link; the assistant chat can add all 6 languages; Telugu and Hindi numbers said in the call's language beside native words; brisker Telugu voice; Claude's prompt loaded during the greeting for a quicker first reply; "Natural" on the speed slider is 1.0×; recording links use a public storage address; test calls say when the ngrok tunnel is off; Vakta admin can set one business's credits; Free plan with 1 agent and 10 one-time credits; paid plans by the month; agent limit per business; calls hold credit; recordings deleted after 15 days; email by SMTP; Testing an agent uses credits; Calls page redesigned; test console can ring any number; Component kit only for the Vakta admin; Instant leads "Try it" rings your test numbers; Integrations and Billing pages redesigned; new integrations: WhatsApp, Google Calendar, Slack, HubSpot; public company and policy pages for Razorpay; Rules tab without text boxes; Calendar: agents book slots on calls; providers chosen in Vakta admin; new Compliance page and Call flow tab, both easy to read and without form boxes until you click; new Home page; trial orange colours with `?look=persimmon`; all Sarvam voices, one voice for all languages; calmer agents when scolded, friendly answers about themselves; error pages and self-reload after an update; landing page with a sample call, rules check and plan finder; incoming calls: monthly add-on, 3 s ring and own greeting; unlink a calling number; Vakta admin: platform admin screens for KYC/DLT approval, plans, prices, credit packs and numbers; earlier: assistant chat bubble, Razorpay credits, landing page, lead page photos, Firebase sign-in, incoming calls)

## In one minute

vkata is a **multi-tenant SaaS where businesses build AI voice agents that phone people** in English, Hindi and Telugu. A business signs up, builds an agent (persona, goal, voice, knowledge), uploads consenting contacts, and starts a campaign. vkata dials through **Plivo**, the agent talks in real time (Pipecat + Sarvam STT/TTS + Claude), and every call is saved with transcript, status history, analysis and cost. Each business sees only its own data.

Main programs: `web` / `web-next` (website), `api` (FastAPI brain), `worker` + `beat` (Celery jobs), `voice-engine` (live call audio), with Postgres, Redis and MinIO/S3.

## Where each topic lives

| Topic | File | Edit it when you change… |
|---|---|---|
| What vkata is, microservices answer, big diagram | [overview.md](docs/workflow/overview.md) | the overall shape of the system |
| The programs, database/Redis/storage, outside vendors | [programs.md](docs/workflow/programs.md) | a service, container, module, Celery task, beat schedule, vendor, env key |
| User journey (sign-up → campaign) | [user-journey.md](docs/workflow/user-journey.md) | a screen or page, the user flow |
| Life of one call, call states, AI conversation | [call-flow.md](docs/workflow/call-flow.md) | the call flow, call states, prompt/voice pipeline |
| Security, tenancy, India compliance gate | [security-compliance.md](docs/workflow/security-compliance.md) | auth, tenancy, compliance rules |
| Folder map, how to run/test, `make` commands | [folders-and-running.md](docs/workflow/folders-and-running.md) | folders, `make` commands, dev setup |
| Build phases summary | [phases.md](docs/workflow/phases.md) | a phase's status (also `docs/progress.md`) |
| Other docs to read | [read-more.md](docs/workflow/read-more.md) | a new doc file |
| Change log | [changelog.md](docs/workflow/changelog.md) | always: one line per workflow change |

Phase status table: `docs/progress.md`. Old per-phase logs: `docs/progress-log.md` (history only).
