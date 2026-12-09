# Runbook: a real test call through Plivo (Phase 5)

This places one real call from your Plivo number to **your own phone**, through the same path a campaign call uses. Nothing else can be dialled: outside staging/production a real provider refuses every number that isn't in `DIAL_ALLOWLIST`.

What you will hear: a short pause, then the agent's AI-identity and recording disclosures in an English (US) voice, a two-tone chime, about 3 seconds of silence, and the call ends. The conversation itself (Pipecat) arrives in Phase 6.

## Before you start

- A Plivo account in the **India data region**, KYC-approved, with an India number you rent (this is your calling number).
- Rotate the Plivo Auth Token that was pasted in chat earlier (Plivo console → API keys) and use the new one.
- ngrok logged in once (`docs/runbooks/local-tunnel.md`).

## 1. Fill in `.env` (never commit it)

```
TELEPHONY_PROVIDER=plivo
PLIVO_AUTH_ID=<your auth id>
PLIVO_AUTH_TOKEN=<your new auth token>
DIAL_ALLOWLIST=+91XXXXXXXXXX          # your own mobile, E.164
```

## 2. Tunnel and public URLs

1. `make up`
2. In another terminal: `make tunnel`. Copy the two printed lines into `.env`:
   ```
   PUBLIC_API_URL=https://<random>.ngrok-free.app
   PUBLIC_VOICE_WS_URL=wss://<random>.ngrok-free.app
   ```
3. `make up` again (containers pick up the new values).
4. Check: `curl $PUBLIC_API_URL/health`.

## 3. Set up the org in the app (http://localhost:5173)

1. **Agents**: create an agent with an AI-identity line and a recording disclosure line; **Publish** it.
2. **Settings → Compliance**: fill in KYC (approved), A2P declaration (confirmed, with a date), DLT entity ID if your number is a 140/1600/1601 number.
3. **Settings → Compliance → Calling numbers**: add your Plivo number, tick "declared for A2P". For a 1601/1600/140 number set the DLT header to Approved. A landline number works for service calls while `ALLOW_LANDLINE_COMMERCIAL=true` (legal question L1, ADR 0007).

## 4. Place the call

The test call runs the compliance gate, so it only works between **09:00 and 21:00 IST**.

```
TOKEN=<access token from the browser: DevTools → Network → any /api/v1 request → Authorization>
ORG=<your organization id: the X-Org-Id header of the same request>
curl -s -X POST http://localhost:8000/api/v1/calls/test \
  -H "Authorization: Bearer $TOKEN" -H "X-Org-Id: $ORG" -H "Content-Type: application/json" \
  -d '{"agent_id": "<agent id>", "to": "+91XXXXXXXXXX"}'
```

The response (202) has the call `id`. A 422 lists every reason the call isn't allowed yet.

## 5. Check what happened

- Call row, state history, webhooks and recordings:
  ```
  curl -s http://localhost:8000/api/v1/calls/<call id> -H "Authorization: Bearer $TOKEN" -H "X-Org-Id: $ORG"
  ```
  Expect events `validating → initiating → ringing → answered → in_progress → completed`, webhooks `ring`, `answer`, `stream`, `hangup`, `recording`, all with `signature_valid: true`, and `billed_duration_s` / `cost_amount` filled.
- Recording in S3 (MinIO console http://localhost:9001, bucket `vkata-local`, prefix `recordings/`), or a 5-minute link:
  `GET /api/v1/calls/<call id>/recordings/<recording id>/url`.
- Logs: `docker compose logs -f api worker voice-engine`.

## If something goes wrong

| Symptom | Likely cause |
|---|---|
| 422 `not_a_test_number` | The number isn't in `DIAL_ALLOWLIST` (exact E.164, then `make up`) |
| 422 with reasons | Compliance setup incomplete, or outside 09:00–21:00 IST |
| Call `failed`, error mentions `plivo 400` | Number not rented on this Plivo account, or Plivo's India compliance application isn't accepted |
| Phone never rings, call stays `initiating` | Plivo can't reach `PUBLIC_API_URL` (tunnel down or URL changed: repeat step 2) |
| Webhooks with `signature_valid: false` | `PLIVO_AUTH_TOKEN` doesn't match the account, or `PUBLIC_API_URL` differs from the URL Plivo called |
| Answered, then silence and hang-up after ~90 s | The voice-engine stream never connected (`PUBLIC_VOICE_WS_URL`); the reconciler ends it |
| Recording `failed` | Plivo "HTTP Auth on recordings" is on but the credentials are wrong, or the file URL isn't a Plivo/AWS host |

When you're done, stop the tunnel (Ctrl+C) and set `TELEPHONY_PROVIDER=fake` again if you want campaigns to use the fake provider.
