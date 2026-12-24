## 1. What vkata does (in one minute)

vkata is a **SaaS website where businesses create AI agents that phone people for them**, in **English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi and Odia** (11 languages, including mixed speech such as Telugu + English). Bengali, Marathi, Gujarati, Punjabi and Odia were added on 2026-12-24. These are all the languages Sarvam's voices can speak; Assamese, Urdu and Nepali can be understood but not spoken, so they are not offered. The website's own menus are in English, with part in Telugu and Hindi.

Think of it like this:

1. A business (for example a real-estate company) **signs up**.
2. It **builds an AI agent**: a name (for example "Kavya"), a personality, a goal ("book a site visit"), languages, a voice, and **knowledge** (FAQs, PDFs about their projects).
3. It **uploads contacts** (people who agreed to be called).
4. It **starts a campaign**: "call these 500 people between 10 am and 6 pm".
5. vkata **dials each person through Plivo** (an Indian phone company API). When the person picks up, the AI agent **talks with them in real time**, answers questions from the knowledge base, and books follow-ups.
6. Every call is **saved**: status history, transcript, latency, recording, follow-ups, cost. Later phases will add **AI analysis** (buying intent, sentiment…) and **dashboards**.

It is **multi-tenant**: many businesses use the same system, and each one sees only its own data.

---

## 2. Is it microservices? (the short answer)

**No, not really. It is a "modular monolith" with a few separate helper services.**

| Style | What it means | Is vkata this? |
|---|---|---|
| **Monolith** | One big program does everything | Partly: the **api** is one program holding all the business logic |
| **Modular monolith** | One program, but cleanly split into modules (auth, agents, calls…) that don't mess with each other | ✅ **Yes, the api is built this way** |
| **Microservices** | Dozens of tiny programs, each with its own database, talking over the network | ❌ **No.** This was deliberately avoided (too complex for this size) |

So the real shape is:

- **1 main brain**: `api` (FastAPI, Python). All business rules live here, split into modules.
- **2 helpers that run separately** because they do very different kinds of work:
  - `worker`: background jobs (dialling, processing documents, imports…).
  - `voice-engine`: the live AI conversation during a phone call.
- **1 website**: `web` (React). During Phase 11–15 a second, new website `web-next` runs beside it (section 4.1b).
- **All share one database** (PostgreSQL). Only the api and worker touch it; the voice-engine never does (it asks the api).

**Why split out the worker and voice-engine?**
- The **voice-engine** must react within milliseconds and keeps a live audio connection for minutes. If it sat inside the api, a slow web request could make the AI stutter on a call, and vice versa.
- The **worker** does slow jobs (reading a 10 MB PDF, dialling 500 numbers). The website should not wait for these, so they run in the background.

The design rule (from `docs/MASTER_PROMPT.md`): *no Kubernetes, no microservices beyond these services, no separate vector database.*

---

## 3. The big picture diagram

```mermaid
flowchart LR
  U[👤 Business user<br/>browser] -->|HTTPS| WEB[web<br/>React website]
  WEB -->|REST /api/v1| API[api<br/>FastAPI<br/>main brain]

  API <--> PG[(PostgreSQL<br/>+ pgvector<br/>all data)]
  API <--> R[(Redis<br/>cache, queue,<br/>rate limits)]
  API <--> S3[(MinIO / S3<br/>files, recordings)]

  API -->|puts jobs in queue| R
  R -->|jobs| WK[worker<br/>Celery]
  BEAT[beat<br/>clock] -->|every 2 s / 60 s| R
  WK <--> PG
  WK <--> S3
  WK -->|make a call| PLIVO[Plivo<br/>phone network]

  PLIVO -->|rings| PHONE[📱 Person's phone]
  PLIVO -->|webhooks: ringing,<br/>answered, hangup| API
  PLIVO <-->|live audio<br/>WebSocket| VE[voice-engine<br/>Pipecat AI]
  VE -->|internal API<br/>config, tools, transcript| API
  VE <--> AI[Sarvam STT/TTS<br/>Claude LLM]
  WK --> OAI[OpenAI<br/>embeddings]
```

Simple version in words:

```
Browser ──► web ──► api ──► database
                     │
                     ├──► Redis queue ──► worker ──► Plivo ──► 📱 phone rings
                     │                                  │
                     ◄──── Plivo tells api "answered" ◄─┘
                                                        │
                     voice-engine ◄── live audio ───────┘
                     (hears, thinks, speaks with AI, reports back to api)
```
