# Integrations: outbound webhooks and Google Sheets (Phase 9)

Admins and owners set these up on the **Integrations** page. Both send the organization's call
results out of vkata, so every change is audited, and no stored credential is ever sent to the
browser.

## 1. Webhooks

### Events

| Event | When | `data` |
|---|---|---|
| `call.completed` | a dialled call ends (any end state: completed, no answer, busy, failed…) | the call: status, times, talk/billed seconds, end reason, contact, campaign, agent |
| `call.analyzed` | the AI analysis of an ended call is stored (also after a re-run) | the call plus `analysis`: outcome, buying_intent, sentiment, satisfaction_score, engagement, qualification, next_action, summary (a correction wins over the AI value) |
| `followup.created` | the agent (during the call) or the follow-up rules (after the analysis) create a follow-up | the follow-up and its contact |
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

### One-time setup (server)

1. Google Cloud console → create a project → **APIs & Services → Library** → enable **Google Sheets API**.
2. **OAuth consent screen**: External, add your Google account as a test user. Scopes:
   `openid`, `email`, `.../auth/drive.file`.
3. **Credentials → Create credentials → OAuth client ID → Web application**. Authorized redirect URI:
   `http://localhost:8000/api/v1/integrations/google-sheets/callback` (locally; your public API URL in
   production).
4. Put the client id and secret in `.env` as `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET`,
   then `make up`.

### Connecting (admin, in the web app)

Integrations → **Connect Google Sheets** → choose the Google account → allow. vkata creates a
spreadsheet "vkata calls" with a header row in that account's Drive and returns you to the page.

- Scope `drive.file`: vkata can only see files it created, not the rest of your Drive.
- The sign-in uses a single-use state (10 minutes) and PKCE.
- The refresh token is stored encrypted; access tokens are refreshed automatically.
- If access is revoked or the sheet is deleted, the card shows the error: reconnect.
- **Disconnect** revokes the token at Google and deletes vkata's copy. The spreadsheet stays yours.
