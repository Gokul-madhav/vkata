# ADR 0008: Call intelligence (Phase 7)

Status: accepted for Phase 7, 2026-12-02. Owner sign-off pending (phase approval).

Scope: after every call ends, record what happened and what the person wanted, as structured data with evidence; let people correct it; turn it into follow-up work; keep enough to measure the analysis over time.

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **Facts before estimates.** No answer, busy, failed, cancelled and blocked calls get their outcome from telephony (`source = telephony`, confidence 1). An answered call where the person never spoke gets outcome `other` by rule (`source = rules`). Only real conversations go to the model (`source = llm`). | Cheaper, never wrong on facts, and the UI can say plainly which values are AI estimates. |
| 2 | **Claude structured outputs** (`output_config.format: json_schema`) with a hand-written schema, then the same shape validated again in Pydantic (ranges such as 0–100 and 0–1 cannot go in the API schema). One retry with the validation errors; then `failed`. | The reply always parses; a bad value is caught and named, not stored. |
| 3 | **Evidence is checked, not trusted.** Each label carries up to 3 quotes with the transcript line number. Quotes that are not (nearly) verbatim in that line are dropped and counted (`dropped_evidence`, shown in the UI). | Stops invented quotes from looking like proof. |
| 4 | **Model per deployment, override per org.** `ANALYSIS_MODEL` (default `claude-opus-5-5`, effort `low`), or `analysis_model` in the organization's settings (Opus 5.5 / Sonnet 5.5 / Haiku 5.5 only). Kept separate from the conversation model (Haiku 5.5, latency-bound). Server-side refusal fallbacks (beta `server-side-fallback-2026-07-01`) on Opus/Sonnet. | Analysis is offline and quality-bound; businesses can trade quality for cost. |
| 5 | **Versioned prompt** `call-analysis/v1`, stored on every row with the model and time. | The evaluation compares versions; old rows stay explainable. |
| 6 | **Corrections are append-only and separate.** `result` (the AI original) is never changed by a person; the typed columns show the latest correction, else the AI value; each correction stores the AI value it replaced. A re-run keeps corrections on top. | Honest audit trail and a clean training/eval signal. |
| 7 | **Follow-up rules in code** (R1 callback, R2 send information, R3 book slot, R4 human callback), never duplicating a task the voice agent already created. | Deterministic and testable; the model only labels. |
| 8 | **Queue in the same transaction as the final status** (`analysis_queue`, global, ids only), swept by beat every 10 s with a 5-minute lease and `SKIP LOCKED`; 20 s delay so the last transcript batch lands; retryable errors back off, max 3 attempts. | No ended call is missed, a dead worker's call is picked up again, and nothing loops forever. |
| 9 | **Usage**: `analysis_input_tokens` / `analysis_output_tokens` per call (a re-run adds; the app may only update `quantity`). | Phase 9 billing needs the cost of analysis. |
| 10 | **Privacy**: transcripts are never logged; the audit entry for a summary correction says only that it changed; DPDP erasure blanks the AI result, summary and correction notes but keeps the labels. | Same rules as Phase 6 transcripts. |

## Evaluation

`GET /api/v1/analysis/dataset` (manager+, audited) exports calls with at least one correction as JSONL (transcript, AI values, human labels). `scripts/eval_analysis.py <file>` writes per-field accuracy and the most common mistakes to `docs/evals/`. Only corrected fields have a human label, so the figure is biased low: use it to compare prompt versions and models on the same set.

## Found on the first real run

The Anthropic workspace in use has a **0 requests/minute limit for Opus 5.5** (Sonnet 5.5 and Haiku 5.5 work). The analyzer now reports that case as a clear, non-retryable error. The local `.env` sets `ANALYSIS_MODEL=claude-sonnet-5-5`. The real call was analysed on Sonnet 5.5: 5,239 input and 1,123 output tokens, 15 quotes, all verified.

## Not decided / later

- A Settings screen to pick the analysis model per org (database setting only for now).
- Analysis in the caller's language, not just English summaries.
- Re-analysing past calls in bulk (only calls that end from now on are queued automatically).
