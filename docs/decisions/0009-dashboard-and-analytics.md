# ADR 0009: Dashboard, analytics, follow-ups and the live campaign view (Phase 8)

Status: accepted for Phase 8, 2026-12-02. Owner sign-off pending (phase approval).

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **Analytics are plain aggregate SQL** over `calls`, `call_analytics`, `call_turn_metrics`, `followup_tasks`, on every request. No materialised views yet. | Always exact and current; pilot volumes are small. Indexes added for the filters (`ix_calls_org_queued`, `ix_calls_org_agent_version`). Revisit in Phase 10 if p95 gets slow. |
| 2 | **One filter object** (`analytics/filters.py`) shared by the call history and analytics: date range (in the org's time zone, on `queued_at`), campaign, agent, status, and the displayed AI outcome/intent/sentiment. Subqueries use aliases so they never collide with the joins of the query they filter. | The same filter means the same calls on both screens; dashboard links open the matching call list. |
| 3 | **Metric definitions are fixed and shown in the UI**: answer rate = answered ÷ dialled; minutes = billed seconds ÷ 60 (talk seconds when no billing); positive = interested / callback requested / meeting scheduled; latency = per-turn response time, opening turn excluded; cost per call = provider cost ÷ calls with a cost. | Numbers people can check by hand; the tests assert them exactly against fixture rows. |
| 4 | **Live view = Redis pub/sub published after commit.** The state machine marks the campaign on the session; a SQLAlchemy `after_commit` hook publishes `{campaign_id}` (no personal data); a rollback publishes nothing. The WebSocket re-reads a snapshot from the database on each message (bursts merged) and every 10 s. | Never shows a change that didn't happen; the database stays the source of truth; works across api and worker processes. |
| 5 | **WebSocket auth with a single-use 60 s ticket** (`POST /campaigns/{id}/live-ticket`, viewer+), not the access token in the URL; the ticket names org, user and campaign; the Origin must be an allowed web origin. Close codes 4401 (no/expired/reused ticket) and 4403 (other org, other campaign, foreign origin). | Browsers can't set headers on WebSockets; tokens in URLs leak into logs; matches the Phase 6 voice-test ticket pattern. |
| 6 | **Callbacks go through the campaign dispatcher**: a new queued call on the same campaign contact with `next_attempt_at` = the chosen time. The compliance gate and calling window are re-checked at dial time; a completed campaign is reopened; stopped campaigns and test calls are refused. Moving a callback moves the same queued call. | No second dialling path that could skip compliance (TRAI/DPDP). |
| 7 | **Follow-up work fields** (assignee, due date, priority, notes) are editable by agent+; scheduling a callback is manager+; all changes audited (notes only as "changed"); erasure blanks notes. | Same role model and privacy rules as the rest of the app. |
| 8 | **Charts are plain SVG** components (no chart library) with the dataviz reference palette slots 1–2, validated for light and dark (orange is under 3:1 on white, so the trend has a legend and a table view); every bar is labelled; hover read-outs. | Small bundle, theme tokens, accessible by construction. |
| 9 | **Call history is paged on the server** (`GET /calls` returns `items/total/page/page_size`). | Lists stay fast as calls grow; this replaced the old 200-row list (the web app was the only caller). |

## Not decided / later

- Materialised views or a read replica for analytics (Phase 10, if needed).
- Reminders for due follow-ups (email/WhatsApp), per spec 5K "architecture now".
- Transcript-to-recording alignment: segment times are from the stream start; the recording starts at answer (≈1 s difference).
