# ADR 0006: AI agents, versioning and the knowledge base (Phase 3)

Status: accepted for Phase 3, 2026-11-29. Owner sign-off pending (phase approval).

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 | `agents` holds a mutable **draft** (`draft_config` JSONB + `draft_revision`). Publishing copies it into `agent_versions` as an immutable row: full JSONB snapshot, rendered system prompt, template version, and typed columns for what we filter on (languages, stt/llm/tts provider and model). | Campaigns and calls (Phase 4+) pin a version id, so a later edit never changes a running campaign, and a call record always points at the exact prompt used. |
| 2 | Immutability is enforced in two layers: `app_user` has only `SELECT, INSERT` on `agent_versions`, **and** a `BEFORE UPDATE` trigger raises. The service never updates a version. | Grants stop the app; the trigger also stops a migration-role mistake. Tested both ways. |
| 3 | Draft saves use optimistic concurrency (`expected_revision` → 409 `draft_conflict`). | Two managers editing the same agent must not silently overwrite each other. |
| 4 | Agent config is one pydantic model (`AgentConfig`, `extra="forbid"`) covering master prompt §5B. Publish-only checks (`publish_problems`) are separate from shape validation, so drafts can be incomplete. | The wizard saves partial work; publishing demands name, objective, greeting, both disclosure lines. |
| 5 | Provider/model choices come from a fixed catalog matching ADR 0001: STT `sarvam/saaras:v4`; LLM `anthropic/claude-haiku-5-5` (default), `anthropic/claude-sonnet-5-5`, `sarvam/sarvam-105b`; TTS `sarvam/bulbul:v4-flash` with one voice per language. Languages: en-IN, hi-IN, te-IN. | Only measured combinations are offered. Adding one is a code change plus a measurement. |
| 6 | System prompt = deterministic template `agent-prompt/v1` (`modules/agents/prompt.py`), snapshot-tested. Bump the version string on any wording change. | The template version is stored with each published version, so behaviour changes are traceable. |
| 7 | Retrieved knowledge goes in the **last user turn** inside `<knowledge><excerpt source=...>` tags, never into the system prompt. Closing tags in document text are neutralised. | The system prompt stays byte-identical across turns, so prompt caching works; documents are quoted as data (prompt-injection hygiene). |
| 8 | Embeddings: **OpenAI `text-embedding-3-small`**, 1536 dimensions (your choice in this phase), behind an `EmbeddingProvider` interface. A deterministic `FakeEmbeddings` is used in tests and refused in production. | Cheap, multilingual enough for en/hi/te FAQs; the interface lets us swap later. |
| 9 | Storage: `knowledge_chunks.embedding vector(1536)` with an **HNSW** index (`vector_cosine_ops`). Retrieval filters org + agent + embedding model + document ready/not deleted, and sets `hnsw.iterative_scan = relaxed_order` so filters don't starve the top-k. Score = 1 − cosine distance; `KNOWLEDGE_MIN_SCORE` (0.2) gates what is given to the LLM. | pgvector 0.8.7 in the dev image supports iterative scans. One DB, RLS applies to chunks too. |
| 10 | Processing is a Celery task (`knowledge.process_document`, `acks_late`, 600 s soft limit): extract → normalise → chunk (600 chars, 100 overlap; was 1200/200, see risks, paragraph/line/sentence-aware) → embed in batches → replace chunks in one transaction. Idempotent and re-checks deletion before writing. Status: `uploaded → processing → ready | failed` with a readable error. | Re-runs and retries are safe; a deleted document never gets chunks back. |
| 11 | Uploads: PDF, DOCX, TXT/MD only, ≤10 MB, sniffed by magic bytes (extension must agree), DOCX zip-bomb limits (≤5000 entries, ≤100 MB uncompressed), encrypted PDFs and >500 pages refused, SHA-256 dedupe per agent. Objects at `orgs/{org}/agents/{agent}/knowledge/{doc}/{filename}` in MinIO/S3. A `FileScanner` hook exists (`NoScanner` now). | Untrusted files; the hook is where ClamAV/GuardDuty goes in Phase 10. |
| 12 | Internal API for the voice-engine at `/internal/v1` (not in the public OpenAPI): `GET /agent-versions/{id}/config`, `POST /agent-versions/{id}/retrieve`. Auth: HS256 JWT signed with `INTERNAL_SERVICE_SECRET`, `aud=vkata:internal`, `iss=vkata-voice-engine`, carries `org`, lifetime ≤300 s (the engine mints 60 s). Config is cached in Redis (`agent-config:v1:{id}`); a wrong org gets 404 from cache or DB. | Versions are immutable, so caching is safe. The org claim keeps tenant isolation on service calls. |
| 13 | Test console: text chat with the real conversation LLM using the draft or a published version, showing retrieved chunks with score and whether they were used. Anthropic only for now (`provider_not_supported` for Sarvam), max 300 output tokens, 60 requests / 10 min per user. Nothing is stored. | Lets you tune persona and knowledge before calls exist. Voice testing comes with Phase 5/6. |
| 14 | Anthropic Python SDK 2.14: thinking disabled, effort low, ephemeral cache control on the system prompt, `max_retries=1`, 20 s timeout. | Same settings as the measured spike (ADR 0001). |
| 15 | Ids stay UUIDv4 (as Phase 2). | Consistency; no ordering need here. |

## Verified provider facts

- OpenAI embeddings, `POST https://api.openai.com/v1/embeddings`: body `model`, `input` (array ≤2048 items, ≤8192 tokens each, ≤300k tokens per request), optional `dimensions`, `encoding_format`; response `data[].embedding`, `data[].index`, `usage.prompt_tokens`; `text-embedding-3-small` defaults to 1536 dims, `-large` 3072. 429 carries `Retry-After`. Source: developers.openai.com/api/reference/resources/embeddings/methods/create, checked 2026-11-29.
- Anthropic: `claude-haiku-5-5` accepts `thinking: {type: "disabled"}` at effort high or below; assistant prefill returns 400 on this model (so the greeting is sent as a normal assistant turn after a synthetic "(The call has connected.)" user turn). Source: Claude API reference bundled with Claude Code, 2026-11-29; SDK `anthropic==2.14.0` types read in the tools image.
- pgvector extension 0.8.7 (`hnsw.iterative_scan`), python `pgvector==0.5.1`; pypdf 7.2.0; python-docx 1.2.0.

## Risks and open items

- **No OCR.** Scanned PDFs fail with "no text". Add OCR only if pilots need it.
- **Token counts are estimates** (chars/4) for chunk sizing; the embedding API's real count is stored per document.
- **Changing the embedding model or dimension** needs a migration and a re-embed of every document. Retrieval already filters by `embedding_model`, so mixed states don't return wrong-space matches.
- **HNSW with tight filters** can still return fewer than k rows for an agent with very few chunks among many; iterative scan mitigates, monitor recall in Phase 7.
- **No virus scanning** yet (hook only).
- **Native-script Hindi/Telugu retrieval is weak** with `text-embedding-3-small` against English-only knowledge (live check 2026-11-29: 0.07–0.15 vs 0.60 for romanised Hinglish). Mitigated by smaller chunks (600/100) and FAQs written in each calling language: 9/10 test questions now get the right knowledge (was 3/10). Still open: native-script questions against English-only *documents*; if pilots show it, measure `text-embedding-3-large` or a lower threshold. The web app should nudge customers to add FAQs per language (Phase 8 polish).
