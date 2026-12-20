# Integrations: webhooks, Google Sheets, Google Calendar, WhatsApp, Slack, HubSpot

Admins and owners set these up on the **Integrations** page. They all send the organization's call
results out of vkata, so every change is audited, and no stored credential is ever sent to the
browser.

## 1. Webhooks

### Events

| Event | When | `data` |
|---|---|---|
| `call.completed` | a dialled call ends (any end state: completed, no answer, busy, failed…) | the call: status, times, talk/billed seconds, end reason, contact, campaign, agent |
| `call.analyzed` | the AI analysis of an ended call is stored (also after a re-run) | the call plus `analysis`: outcome, buying_intent, sentiment, satisfaction_score, engagement, qualification, next_action, summary (a correction wins over the AI value) |
| `followup.created` | the agent (during the call) or the follow-up rules (after the analysis) create a follow-up | the follow-up and its contact |
| `call.missed` | an outgoing call ends with no answer or busy | the call |
| `lead.interested` | the analysis says interested, meeting scheduled or high buying intent (again after a re-run) | the call plus `analysis` |
| `information.requested` | during a call the caller asks for details | the follow-up, the phone and the agent |
| `appointment.booked` / `appointment.updated` | a booking is made / changed, moved or cancelled (not blocked time) | the booking as it is now |
| `webhook.test` | "Send test event" | a message |

The body is built when it is sent, from the current records. After a contact is erased, its
name and number are `null`.

```json
{
  "id": "3f6c…",                       // event id: the same on retries and replays
  "type": "call.completed",
  "created_at": "2026-12-02T10:15:03.120000+00:00",
  "organization_id": "…",
  "data": { "id": "…", "status": "completed", "to": "+9198…", "contact": {…}, … }
}
```

### Verifying a request

Every request has these headers:

| Header | Value |
|---|---|
| `X-Vkata-Event` | the event type |
| `X-Vkata-Event-Id` | the event id: de-duplicate on it |
| `X-Vkata-Delivery` | this delivery's id |
| `X-Vkata-Timestamp` | unix seconds when it was signed |
| `X-Vkata-Signature` | `v1=` + hex HMAC-SHA256 of `"{timestamp}.{raw body}"` with your secret |

```python
import hashlib, hmac, time


def verify(secret: str, headers, raw_body: bytes) -> bool:
    ts = int(headers["X-Vkata-Timestamp"])
    if abs(time.time() - ts) > 300:  # older than 5 minutes: reject (replay)
        return False
    expected = (
        "v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    )
    return hmac.compare_digest(expected, headers["X-Vkata-Signature"])
```

Use the **raw** body bytes, not re-serialised JSON. Answer with any 2xx within 10 seconds; do
slow work afterwards.

### Secrets

The signing secret (`whsec_…`) is shown **once**, when the endpoint is created or when you click
"New secret". vkata stores it encrypted (Fernet, `ENCRYPTION_KEYS`) and shows only its last 4
characters afterwards.

### Retries, the delivery log and replay

- 2xx = delivered. Anything else (timeout, connection error, non-2xx, a redirect) is retried after
  1 min, 5 min, 30 min, 2 h and 6 h (`WEBHOOK_MAX_ATTEMPTS=6` tries in all), then marked failed.
- The delivery log shows every try's HTTP status, time taken and a short error. It never stores
  the body you were sent or the body you answered.
- **Replay** sends the same event (same event id) again as a new delivery.
- A turned-off or deleted endpoint gets nothing; its pending deliveries fail.

### Address rules

URLs must be `https://` with a public host. Private, loopback and link-local addresses are refused
when saving and again **after DNS lookup at every send**. For a receiver on your own machine set
`WEBHOOK_ALLOW_PRIVATE_URLS=true` in `.env` (local only; refused in staging/production), or use a
public test receiver such as webhook.site.

## 2. Google Sheets

Adds one row to a spreadsheet for every subscribed event (`call.analyzed` by default): date, contact,
phone (last 4 digits unless "Write full phone numbers" is on), campaign, agent, call status, talk
time, outcome, intent, sentiment, satisfaction, next action, summary, call id. Values are written as
plain text (`valueInputOption=RAW`), so nothing in a transcript or name can run as a formula.

### Your own Google keys (each business, once)

Every business uses its own Google Cloud project. Nothing is set on the server. The Integrations page shows
these steps with pictures.

1. Google Cloud console → create a project → **APIs & Services → Library** → enable **Google Sheets API** and **Google Calendar API**.
2. **OAuth consent screen**: External, then **Publish app** (in Testing, Google ends the connection after 7 days). Google Workspace: choose Internal. Scopes:
   `openid`, `email`, `.../auth/drive.file`, `.../auth/calendar.events.owned`.
3. **Credentials → Create credentials → OAuth client ID → Web application**. Authorized redirect URI:
   `http://localhost:8000/api/v1/integrations/google-sheets/callback` (locally; your public API URL in
   production).
4. Paste the client ID and secret on the Integrations page. They are stored encrypted for that business only,
   and work for Google Calendar too. The server only needs `GOOGLE_OAUTH_REDIRECT_URL` (its public API address).

### Connecting (admin, in the web app)

Integrations → Google Sheets → **Connect** → paste the keys → choose the Google account → allow. vkata creates a
spreadsheet "vkata calls" with a header row in that account's Drive and returns you to the page.

- Scope `drive.file`: vkata can only see files it created, not the rest of your Drive.
- The sign-in uses a single-use state (10 minutes) and PKCE.
- The refresh token is stored encrypted; access tokens are refreshed automatically.
- If access is revoked or the sheet is deleted, the card shows the error: reconnect.
- **Disconnect** revokes the token at Google and deletes vkata's copy. The spreadsheet stays yours.

## 3. Google Calendar

Bookings made in Vakta (by the agent or by hand) are copied to the main calendar of the connected
Google account. Moving or cancelling a booking changes the same Google event. Erasing a contact
removes it. It works one way: events made in Google do **not** block times in Vakta.

It uses the same Google keys and the same redirect address as Google Sheets. Google may show a "Google hasn't
verified this app" page: it is the business's own app, so they can go on.

## 4. WhatsApp (Meta WhatsApp Cloud API)

Each business uses its own WhatsApp Business account and pays Meta for its messages.

**Connect:** in Meta Business settings → System users, generate a token with
`whatsapp_business_messaging`, `whatsapp_business_management` and `business_management`. Paste it with
the phone number ID and the WhatsApp Business account ID. Vakta checks all three before saving.
Meta may offer a token that ends after 60 days: the card then shows an error until a new one is pasted.

**Messages.** Each has its own switch, template and blanks:

| Message | Goes to | When |
|---|---|---|
| Details | caller | they ask for details on a call (once per call; the follow-up task stays open with a note) |
| Appointment | caller | the agent books a slot; again when that booking is moved |
| Missed call | customer | an outgoing call is not answered (once per number in 24 hours; not for test calls) |
| Team alert | your team's number | a call ends with an interested lead (once per call) |

- WhatsApp allows only **approved templates** here. Usable: text only, numbered blanks (`{{1}}`), no
  picture or file on top, no blanks in buttons. Others are not listed.
- Numbers on the do-not-call list get nothing. The admin must tick that customers agreed to WhatsApp.
- A message is tried again for at most 1 hour. If no answer came from Meta, it is not tried again, so
  nobody gets it twice.
- "Succeeded" means Meta accepted it. Vakta does not track if the phone received or read it.

## 5. Slack

Create a Slack app → Incoming Webhooks → add one for a channel → paste its URL. Choose the events.
Phone numbers show only the last 4 digits unless you switch that off.

## 6. HubSpot

HubSpot → Development → Keys → Service keys → create one with read and write for contacts and notes →
paste it. After each answered, analysed call, Vakta finds the person by phone number (or adds them) and
adds a note with the result and summary. Contacts already in HubSpot are not changed. Test calls and
unanswered calls are left out.

## 7. The delivery log

Every message to every app is in the delivery log. "Not sent: …" means it was left out on purpose, with
the reason. Code: `apps/api/app/modules/integrations/` (one file per app, shared parts in `connectors.py`).
