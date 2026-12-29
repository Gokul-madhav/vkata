## 8. The life of one phone call (the most important part)

### 8.1 Story version

1. **Queued.** Campaign start (or a test call) creates a call row with status `queued`.
   **Instant leads:** a lead from a lead page or the owner's site creates the `queued` call itself, due "now + wait time" (default 5 min). If that falls outside calling hours, the owner's choice applies: call when hours next open (+ the wait), keep it for a person, or don't call. The same number already waiting for a call is not queued twice. Each lead is a new "round" on the same job, so its retries get their own keys (`lead:<id>`, `lead:<id>#2`, …). The public lead page and its thank-you page say when the call really comes: "in a few minutes" only when it is due within 15 minutes, else for example "tomorrow after 10 AM", and no call is promised when Take leads is off. The person can choose a time of day on the page; the call waits for that slot, but never outside calling hours. The booking calendar decides the opening hours. A new agent's description that states opening hours can fill the calendar, and the agent page warns when the agent's text says other hours than the calendar (`appointments/stated_hours.py`; reads plain English sentences only).
   **Incoming calls** skip steps 1-5: the person calls one of our numbers, Plivo asks the incoming-calls Answer URL, vkata creates the call (`ringing` → `answered`, direction `inbound`), takes a slot and answers with the XML of step 7, but with a `<Wait>` first so the caller's phone **rings `INBOUND_RING_S` seconds** (default 3) before the agent picks up (nothing is billed while it rings; recording then starts when the voice stream connects, not at answer). The agent opens with its **incoming call greeting** (`inbound_greeting`; empty = "Hello, thank you for calling. How can I help you today?" in its first language) instead of the outgoing greeting, and its prompt is told the person called us. The business needs an active **Incoming calls add-on** (monthly, bought on Billing; `INBOUND_ADDON_REQUIRED`): without it the caller hears "this number is not taking calls" and nothing is created. No consent, DND or calling-window check (the person called us); disclosures, recording, analysis, cost and minutes work as for outgoing calls. The hangup arrives on the Application's Hangup URL and is processed like step 11.
2. **Dispatcher wakes up.** Every 2 seconds, beat tells the worker "dispatch". The worker picks due calls from the database (`FOR UPDATE SKIP LOCKED`, so two workers never pick the same call).
3. **Validating.** The **compliance gate** checks consent, DND, suppression list, calling window, KYC, number series… If anything fails → `blocked_compliance` (with every reason listed).
4. **Capacity check.** Redis counters make sure we don't exceed calls-per-second or the campaign's concurrency. If full → back to `queued`.
5. **Initiating.** The worker asks **Plivo** to dial, giving it signed callback URLs that contain our call ID.
6. **Ringing.** Plivo calls the phone and sends a signed **ring webhook** to the api. The api stores the raw webhook, checks the signature, ignores duplicates, and moves the call to `ringing`.
7. **Answered.** The person picks up. Plivo asks the api's **Answer URL** "what should I do?". The api replies with XML: speak the disclosures, then `<Stream>` audio to `wss://…/ws/plivo` with a **short-lived per-call token**.
8. **In progress.** Plivo opens a WebSocket to the **voice-engine**. The voice-engine checks the token, fetches the agent version's config from the api (cached in Redis), and starts the AI pipeline. It tells the api "stream started" → `in_progress`.
9. **Conversation.** The AI talks (section 9). Transcript lines, per-turn latency and follow-ups are posted to the api.
10. **End.** The AI calls `end_call` (or the person hangs up). The voice-engine sends final usage (STT seconds, LLM tokens, TTS characters).
11. **Hangup webhook.** Plivo sends duration, hangup cause and cost → `completed` (or `no_answer`, `busy`, `failed`).
12. **Recording**: normally only if the agent has a recording disclosure line, and recording starts after that line is spoken. **Local development:** with `RECORD_CALLS_SILENTLY=true` in `.env`, every answered call (test and campaign) is recorded from the moment it is answered, without saying anything. The app refuses to start with this switch in staging/production, because real customers must be told. The worker downloads the recording from Plivo into MinIO/S3.
12b. **Cost.** When the call ends, its cost is worked out in rupees (`apps/api/app/modules/calls/costs.py`) and shown on the call page and in the call list: Plivo's own charge (it reports US dollars with no currency, converted at `COST_USD_INR`) + speech-to-text seconds + conversation AI tokens + voice characters + call-analysis tokens, each at the vendor's list price, + a rough hosting share (`COST_INFRA_INR_MONTH` spread over `COST_INFRA_MINUTES_MONTH`). Only the Plivo line is a real bill; the rest are estimates (no GST or discounts). A 2.5-minute Telugu call costs about ₹7.8 (≈ ₹3.2/min).
13. **Retry?** For `no_answer` / `busy`, a new attempt is scheduled if attempts remain and consent is still valid. If Plivo **refused the dial before anything rang** (rate limit, its own concurrency limit, unreachable), the call is tried again a minute later **without using up an attempt**, up to `DIAL_ERROR_RETRIES` (default 3) times, and the dispatcher stops that campaign's pass at once instead of failing the rest of the batch.
14. **Safety net.** Every 60 s, `telephony.reconcile` finds calls stuck too long (for example ringing > 90 s) and asks Plivo what really happened. It finds calls through their concurrency slot; an expired slot is no longer deleted by the dispatcher (it just stops counting), so the reconciler always sees it. Every 5 min, `telephony.repair` redoes lost work: Plivo callbacks stored but never processed (for example Redis was down), recordings never copied, and calls in flight without a slot. If Redis is down when a callback arrives, Plivo still gets 200: the callback is safely stored and processed later.
15. **Analysis** (Phase 7). When a call reaches a final status it is put in `analysis_queue` in the same database step. About 20 s later (so the last transcript lines have arrived) the worker analyses it:
    - no answer / busy / failed / cancelled → the outcome is a **fact from the phone network**, no AI is used;
    - answered but the person never spoke → outcome "other" **by rule**, no AI;
    - otherwise the **AI reads the transcript** and returns outcome, intent, sentiment, satisfaction, engagement, qualification, next action, objections and a summary. Every value has a confidence and quotes; quotes that are not really in the transcript are thrown away. If the AI's answer has the wrong shape it is asked once more; rate limits are retried later (up to 3 tries).
    - **Follow-up rules** in code (not the AI) then add tasks: callback requested → `callback`; send information → `send_information`; meeting → `book_slot` (not when the agent already booked it in the calendar); transfer to a human → `human_callback` (never a duplicate of one the agent already made).
    - The AI's tokens are saved as usage (`analysis_input_tokens`, `analysis_output_tokens`).
16. **Live view** (Phase 8). Every status change of a campaign call is published on Redis channel `campaign-live:<id>` **after the database commit** (ids only, no personal data). The campaign page holds a WebSocket (`/api/v1/ws/campaigns/<id>`, opened with a 60-second single-use ticket from `POST /campaigns/<id>/live-ticket`, origin checked) and receives a fresh snapshot: queued / ringing / in progress / completed / not connected, calls on the phone now, and calls just finished. Another org's campaign is refused (close code 4403).
17. **Callbacks** (Phase 8). A manager can schedule a callback on a follow-up. It becomes a new `queued` call on the same campaign contact, due at that time, and goes through the **campaign dispatcher** like any attempt, so the compliance gate (consent, DND, suppression, KYC) and the calling window are checked again when it is dialled. A finished campaign is reopened for it. Test calls can't be called back automatically. Marking the follow-up done or cancelled cancels its waiting call. When a person asks on a call to be rung at another time, the agent says the **team** will call, and the follow-up starts with "Asked to be called: …" (from the AI analysis). A person has to schedule it.
18. **Outbound events** (Phase 9). In the same database transaction as the change, vkata writes an "outbox" row for every subscribed webhook endpoint and connected integration: `call.completed` when a dialled call ends, `call.analyzed` when its analysis is stored, `followup.created` when a follow-up is made. The worker sends them within seconds (signed `X-Vkata-Signature`), retries failures for about 9 hours, and keeps a delivery log that admins can replay from. The body is built at send time, so an erased contact is never sent.
19. **Plan limits** (Phase 9). Before a campaign dials, the dispatcher checks the org's plan: if this period's minutes are used up (or the subscription is cancelled) the calls **wait in the queue** instead of failing. The concurrent-call limit is the lower of the plan's and `ORG_DEFAULT_MAX_CONCURRENT`. On top of that, `PROVIDER_MAX_CONCURRENT` caps the calls of **all** orgs together: it is **10** in `.env.example` since 20 Dec 2026 (2 if not set). The dialler was load-tested at 10 calls at once with a pretend phone company; listening for speech uses about 0.25% of one processor core per call. Plivo would allow 50. Go above 10 only after a test with real calls (watch the reply delay).
    **Credit is held while a call runs** (`calls.reserved_s`): before a call starts, its longest possible length is set aside, so several calls together can't use more credits than are left. With little credit left the call gets a shorter limit and the agent says goodbye in time; with less than 1 minute free no new call starts. When the call ends, what it didn't use is free again. Test calls are refused with a message; creating an agent or inviting a person beyond the plan's limit is refused too.

### 8.2 Call status diagram

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> validating : dispatcher picks it
  validating --> blocked_compliance : gate says no
  validating --> queued : no capacity
  validating --> initiating : gate OK
  initiating --> ringing : Plivo accepted
  initiating --> failed
  ringing --> answered : person picked up
  ringing --> no_answer
  ringing --> busy
  ringing --> failed
  answered --> in_progress : voice-engine connected
  in_progress --> completed : hangup
  in_progress --> failed : engine error
  queued --> cancelled
  completed --> [*]
```

**Rules that keep it correct** (`apps/api/app/modules/calls/state.py`):
- All status changes go through **one function**, which locks the row and writes a history row (`call_events`) in the same transaction.
- **Final states never change** (completed, no_answer, busy, failed, cancelled, blocked_compliance).
- Webhooks can arrive **late or out of order**; older events are stored but ignored.
- **Never driven by the AI.** Only the dispatcher, Plivo webhooks, the voice-engine lifecycle and reconciliation can move a call.
- A dial that might have gone through (timeout) is **never re-dialled**, so nobody gets called twice.

### 8.3 Sequence diagram

```mermaid
sequenceDiagram
  participant W as worker
  participant P as Plivo
  participant C as 📱 Person
  participant A as api
  participant V as voice-engine
  participant AI as Sarvam + Claude

  W->>P: Make call (signed callback URLs)
  P->>C: ring ring
  P->>A: ring webhook → ringing
  C-->>P: answers
  P->>A: Answer URL → answered
  A-->>P: XML: disclosures + Stream (token)
  P->>V: WebSocket audio + token
  V->>A: get agent config, "stream started" → in_progress
  loop every turn
    C->>V: speech (via Plivo)
    V->>AI: STT → LLM → TTS
    AI-->>V: voice
    V-->>C: reply (via Plivo)
    V->>A: transcript + latency
  end
  V->>A: completed + usage
  P->>A: hangup webhook → completed
  W->>P: fetch recording → S3
```

### 8.4 Testing without a real phone

- **`TELEPHONY_PROVIDER=fake`** (the default): no real calls. The result depends on the **last digit** of the number: 0–5 completed, 6 no answer, 7 busy, 8 failed, 9 rejected.
- **Browser Voice console:** talk to your agent through the microphone, same pipeline as a phone call.
- **Real test calls:** `TELEPHONY_PROVIDER=plivo`, `make tunnel` (if it is off, the app says so and does not dial), then *Agent → Test → Phone call* or *Calls → Make a call*. You can ring **any Indian number** after ticking that the person agreed; saved numbers need no tick. The do-not-call list, calling hours, KYC and plan limits still apply, each call is in the audit log, and a business can ring at most 30 unsaved numbers an hour (`RATE_TEST_CALL_ORG`). **Instant leads** (your page, your website and "Try it") also ring **any Indian number**, because a lead is saved only when the person ticked that they agree to be called. Normal campaigns on a local server still use only `DIAL_ALLOWLIST`. Guide: `docs/runbooks/plivo-test-call.md`.

---

## 9. How the AI conversation works inside the call

The voice-engine runs a **pipeline**: audio flows through steps like water through pipes.

```
Caller audio ─► VAD ─► STT ─► LLM (+ tools) ─► TTS ─► audio back to caller
             (is someone   (Sarvam:      (Claude Haiku:     (Sarvam Bulbul:
              speaking?)   speech→text)   decides reply)     text→speech)
```

| Step | Meaning |
|---|---|
| **VAD** (Silero) | Voice Activity Detection: notices when the person starts and stops talking |
| **STT** | Speech-to-text: turns their words into text (English, 10 Indian languages, or mixed speech) |
| **LLM** | Reads the system prompt (persona, goal, rules) + conversation so far and writes the reply |
| **Tools** | The LLM can call: `retrieve_knowledge` (search the knowledge base: the AI gives a few English search words, our code adds the caller's own last words), `check_slots` (free times in the calendar), `book_slot` (books one), `send_information`, `transfer_to_human`, `record_opt_out`, `end_call` |
| **Speech preparation** | Just before the TTS, each sentence is tidied for the voice: markdown and emoji removed, numbers, money, dates and times written out the way people say them (English), numbers said in English even inside Telugu or Hindi ("five thousand రూపాయలు", switch `SPEECH_NUMBERS_IN_ENGLISH`), except a number up to 100 right before a Telugu or Hindi word, which is said in that language ("మూడు గంటలకు", not "three గంటలకు"), ₹ and % given their word in the call's language (Hindi, Telugu, Tamil, Kannada, Malayalam), phone numbers and OTPs read digit by digit, acronyms from the pronunciation dictionary. Indian-language words are never changed. Only the voice gets this version: the transcript and the AI's memory keep the original. Under 0.2 ms a sentence, no extra AI or network call |
| **TTS** | Text-to-speech: turns the reply into a natural voice. The reply streams: each sentence goes to Sarvam as soon as Claude finishes writing it, and Sarvam starts speaking once about 30 characters are ready (`TTS_*` settings, `docs/speech-delivery.md`) |

**Booking a slot during a call:**

1. The caller asks for an appointment. The agent knows today's date, so "tomorrow" becomes a real date.
2. The agent calls `check_slots`. The api works out the free times right then: booking hours, minus bookings and blocked time. It offers two or three.
3. The caller agrees. The agent calls `book_slot`. The api locks the business's calendar, checks again and saves. If someone took that time a second ago, nothing is booked and the agent offers the nearest free ones.
4. The agent says "booked" only after the api says so. Booking again on the same call **moves** the booking, so there is never a double.
   Connected apps hear about it too: Google Calendar gets the event and, if switched on, the caller gets a WhatsApp confirmation.
5. If "Agents can book during calls" is off, the agent only takes the request: it becomes a `book_slot` follow-up and a person confirms.

In the browser voice test the free times are real, but nothing is booked.

**Conversation rules:**
- **Sound like a person, not an IVR:** at call time the voice-engine adds natural phone-conversation rules to the agent's prompt (short replies that match the caller, one question at a time, greet once, no "umm" fillers, answer an interruption instead of restarting, reply in the caller's language and mirror Hindi/Telugu-English mixing, never invent facts).
- **Upset callers:** if someone scolds or shouts, the agent stays calm, says one sincere sorry, shows it understood and offers help (or a later call). It never argues. If the insults go on, it says a polite goodbye and ends the call.
- **Which language to reply in** is decided by our own code, not by the AI (`shared_schemas/reply_language.py`, `conversation/reply_guide.py`): the caller's words decide, and a few English words inside Telugu or Hindi don't change it. A short note such as "(Reply in Telugu. ...)", with a reminder about style and the question the agent just asked, goes with each thing the caller says. No extra AI or network call, and the saved (cached) prompt stays usable. The chat test does the same.
- **Facts:** the agent gives a price, a time, a length or a policy only if it is in its own texts, its knowledge or a tool answer. Else it says it does not know and offers a call back or a message. It uses only the part of the found facts that answers the question, and never says the caller asked about something they did not.
- **Questions about the agent:** "who are you?" gets its name, the business and why it is calling. Age or where it lives gets a light, friendly answer ("that one stays a secret!") with nothing made up. Only if the caller really asks "are you a human or a robot?" does it say, warmly, that it is an AI assistant. It never claims to be human. These rules are added live to every call (`CARE_GUIDE` in the voice-engine's `conversation/tools.py`), so published agents get them without publishing again; the test console uses the same rules from `prompt.py`.
- **Contact details in the agent's text:** `{{name}}` and any `{{field}}` (for example `{{pending_amount}}`) are filled from the contact on each call; the field name is the contact's extra column (`agents/personalize.py`). A detail the contact does not have, or a test call to a number typed by hand, is left out of the talk and never read aloud.
- **Reacting like a person:** a problem gets a kind word first ("అయ్యో, పర్లేదు అండి"), never thanks; a date or amount is checked back once as a short question; thanks only at the goodbye. Telugu and Hindi dates are said in that language ("డిసెంబర్ 30").
- **Disclosures first** (fixed text, not AI-generated, cannot be interrupted): "I am an AI assistant…", "this call is recorded…" (if configured).
- **Call start:** when the call connects, the voice-engine asks the api for the call's agent (up to `API_SESSION_TIMEOUT_S`, default 8 s, plus one retry if the api could not be reached). If that fails the call is hung up and the voice-engine log says `voice session refused`.
- **Calls that cost the business nothing:** our voice never connected, the voice provider had no credits, a technical fault ended the call, or we lost track of it (`billed_seconds()` in `billing/service.py`). The phone company's cost is still stored for you.
- **Voice provider out of credits:** if Sarvam (speech-to-text or the voice) says the account has no credits left, the call ends at once with the end reason `vendor_credits` ("Voice provider out of credits" on the call page), and the voice-engine log says `vendor credits exhausted`. Fix: add credits in the Sarvam dashboard; nothing to restart. Since 23 Dec 2026 all automatic calls (campaigns and Instant leads) also **pause for 5 minutes**, so people aren't rung by an agent that can't speak. The waiting calls stay in the queue.
- **Background sound:** an agent can play a quiet background sound (office, call centre, café, quiet room, retail) behind its voice for the whole call, set on the agent page ("Background sound" + "Background volume"). Files: `apps/voice-engine/assets/ambient/`.
- **Hearing names:** speech-to-text gets the agent's place, project and option names (from capture-field choices and the business info) as key terms, so "Ameerpet" is not heard as something else. The agent also checks a name it is unsure of ("Ameerpet, right?").
- **Pauses, unclear words and frozen lines (26 Dec 2026):** the agent takes a short breath (`TTS_SENTENCE_PAUSE_MS`, default 0.2 s extra) between sentences. If the caller's words were not heard clearly, it asks them to say it again instead of saying "I understand". The words "AI", "robot", "human" and "ad" are always given to the speech recognition as hints, so "are you a robot?" is heard and answered honestly. If the caller's audio stops for `LINE_FREEZE_S` (1 s), the voice-engine log says `line froze`, and the end-of-call line shows whether our program or the network was the cause.
- **Barge-in:** if the person interrupts, the agent stops talking immediately: its audio is dropped at every step (voice, voice-engine, Plivo), so an old answer never plays afterwards. Only real words count: while the agent speaks, the person must say `BARGE_IN_MIN_WORDS` (default 3) words to interrupt it, so a video or people talking nearby do not stop it mid-sentence. `TTS_BARGE_IN_ENABLED=false` turns interruptions off.
- **Silence:** no answer → "Are you still there?" → then a polite goodbye.
- **Max duration:** near the limit the AI is told to wrap up.
- **Opt-out:** "don't call me" → recorded in the suppression list, call ends. The AI model has a tool for this, and since 23 Dec 2026 a fixed check (`conversation/opt_out.py`) also listens for the plain ways of saying it in all 11 languages and saves it at once, even if the model forgets. "Don't call me now" does not count: that is a request to call later. If saving fails during the call, the agent does not claim it was saved, and the api records the opt-out anyway when the call ends with reason `opt_out`. If a person's data is erased while they are being rung or are on the line, the call still ends normally and frees its line; no phone number, words or recording are kept. Every dial (campaign, retry, callback, lead, "call now") passes one last check just before ringing: a deleted contact or agent is not called.
- **Provider failure:** fallback phrase, never more than ~3 s of dead air ("one moment" is said at once, even while the AI hangs), then end politely. A goodbye is said only once.
- **Latency measured per turn** (STT, LLM first token, TTS first byte, total). On 23 Dec 2026, 21 browser test conversations (56 replies in Telugu, English and Hindi) gave a middle value of **1.30 s**, with 95% under 1.7 s. The target is 1.0 s, so it is not met yet. A real phone call adds the phone network's own delay. What keeps it short:
  - **Early reply** (`conversation/early_reply.py`, off switch `EARLY_REPLY_ENABLED=false`): the agent waits 0.3 s to be sure the caller has finished. Claude is now asked during that wait, not after it. The reply is held back until the wait is over, and thrown away if the caller goes on speaking, so nobody is cut off. It saves about 0.3 s per reply and costs a few extra AI tokens.
  - Claude reads the agent's instructions while the greeting plays (`prewarm_llm` in `conversation/providers.py`).
  - Sarvam's silence before the first word is skipped (`TTS_TRIM_START_SILENCE`, saves 0.1 s or more). This was never part of the measured time, but the caller hears it.
  - The first words of a reply are spoken at the first comma (`TTS_AGGREGATION_MODE=first_phrase`).
- **Privacy:** no transcript text or full phone numbers in logs.
