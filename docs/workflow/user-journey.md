## 7. The user journey, step by step

```mermaid
flowchart TD
  A[1. Sign up<br/>creates user + organization] --> B[2. Verify email<br/>link in api log locally]
  B --> C[3. Invite team<br/>roles: owner/admin/manager/agent/viewer]
  C --> D[4. Compliance settings<br/>KYC, A2P, DLT, calling numbers]
  D --> E[5. Create AI agent<br/>6-step wizard]
  E --> F[6. Add knowledge<br/>FAQs, PDF, DOCX]
  F --> G[7. Test console<br/>chat or talk in the browser]
  G --> H[8. Publish agent<br/>frozen version v1, v2...]
  H --> I[9. Import contacts<br/>+ record consent]
  I --> J[10. Create campaign<br/>agent version, contacts, window, concurrency]
  J --> K[11. Start campaign]
  K --> L[12. Calls happen<br/>watch live]
  L --> M[13. Review calls<br/>transcript, recording, follow-ups]
```

What happens behind each step:

| Step | Behind the scenes |
|---|---|
| **Sign up / sign in (Firebase)** | On web-next, with Firebase set up: Google, phone code, email link, or email + password. Firebase proves who you are; the api swaps its token for a Vakta session. A new person answers one short form (name, business name, and an email if they used their phone), which creates the account and organization. Someone who already had a Vakta password signs in once with Google or an email link (same email), and the accounts are joined |
| **Sign up** | api hashes the password (Argon2id), creates the user **and** an organization, you become owner |
| **Verify email** | A signed link is "sent" (locally it's printed in `make logs S=api`, line `DEV EMAIL`). You must be signed in to that account when you open it; if not, the page asks you to sign in first |
| **Create agent** | Saved as a **draft** with a revision number (stops two people overwriting each other) |
| **Upload a document** | api checks type/size, stores the file in MinIO, queues a job → worker extracts text, cuts it into ~600-char chunks, gets embeddings from OpenAI, stores them in pgvector. Status: uploaded → processing → ready / failed |
| **Test console** | api searches the knowledge for your question, sends prompt + knowledge to Claude, shows the reply and which chunks were used. When the question is not in English, one small extra AI request (paid with the same credits) makes English search words first |
| **Publish** | The draft is copied into an **immutable agent_version** (database trigger blocks any change). Calls always use a fixed version, so you know exactly what the agent said |
| **Import contacts** | File stored in MinIO, worker reads rows, validates phone numbers, de-duplicates |
| **Instant leads agent** | Pick "Instant leads" on Home. The builder asks one more question: *build a web page for your business?* Yes = an AI-written page with a call-back form (2 credits). No = a form link and a lead address for your own site. Then on the agent's **Instant leads** tab: choose the number, calling hours and wait time, publish the agent, switch on **Take leads**. Each lead gets a call about 5 min later; the tab lists every lead and its call. "Edit with AI" changes the page for free |
| **Incoming calls agent** | Pick "Incoming calls" on Home and build the agent. On its **Incoming calls** tab: publish it, tick the number(s) it should answer (one agent per number), and check "Phone line" says Connected. Then call the number. Incoming calls show in Calls with an "Incoming" tag |
| **KYC and numbers approved (Vakta admin)** | When a platform admin is set up (`PLATFORM_ADMIN_EMAILS`), the business submits KYC and adds numbers; the Vakta team opens **Vakta admin** (sidebar → Platform, only for them) and approves KYC and DLT headers there. The same screen sets each business's plan, gives free credits, adds calling numbers, edits plan prices and credit packs, and shows the platform rules |
| **Book a slot** | Open **Calendar**, set **Booking hours** once. After that agents book free times during calls, and the booking appears in the calendar within seconds. You can also book or block time yourself; agents see it at once |
| **Let customers book themselves** | **Calendar → Share booking link**, switch it on, then copy the link or share it on WhatsApp. The customer opens it, picks a free day and time, and types their name and mobile number. The booking appears in the calendar with the tag "Booked by the customer". The phone number and address you fill in under Calendar settings show on the booking page and after booking. **Make a new link** stops the old one |
| **Unlink a number** | Numbers & compliance → **Unlink** (admins/owners). A number belongs to one business at a time; unlinking frees it so it can be added to another business. Past calls keep the number they were made from. Refused while a campaign that uses it is scheduled, running, paused or stopping (stop it first, or switch off Take leads), or while a call on it is not finished. Incoming calls on it stop at once |
| **Someone asks to be forgotten** | On the contact: **Erase**. Not a contact, or no contact page? Compliance → do-not-call list → type the number and tick "Also erase everything" (admins and owners) Uploaded contact files with their number are deleted too. Later the app shows "(deleted at this person's request)" |
| **Incoming calls add-on** | To let an agent answer the business's numbers, an admin/owner buys the **Incoming calls** add-on on **Billing** (or from the agent's Incoming calls tab): Razorpay, 30 days per payment, renew any time to add days. A warning shows 5 days before it ends; when it ends, callers hear "not taking calls" until they pay again (settings are kept) |
| **Start campaign** | Preflight checks (agent published, compliance OK, valid window). In one transaction, creates a `queued` call for each contact. Returns immediately (202) |
| **When a call fails** | The calls list, the call page and the phone test say what happened and what to do next, in plain words (number switched off, line busy, declined, number not on the test list, a calling rule stopped it). A call where nobody talked shows only this and its details, with no empty recording or transcript |
| **Follow-ups** | **Follow-ups** shows what each person asked for and their number: tap it to call. Add one by hand with **Add a follow-up** on a contact, or **Add** on a call |
| **While a campaign runs** | The campaign page says why people still wait: outside calling hours, a second try later, called minutes ago, all lines busy, no credits, or next in line, with the time when it is known (`campaigns/waiting.py`) The **Results** part shows what came out of it |
