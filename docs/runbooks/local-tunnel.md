# Runbook: local tunnel for Plivo (ngrok)

Plivo must reach your machine over the internet: the **Answer URL** and webhooks over HTTPS (api), and the **audio stream** over WSS (voice-engine). Locally, ngrok provides both (ADR 0004 #6).

## One-time setup

1. Install ngrok (already installed here: `ngrok version` → 3.39).
2. Log in once: `ngrok config add-authtoken <token from dashboard.ngrok.com>`. `ngrok config check` must report a valid file.

## Every session

1. Start the stack: `make up`.
2. In a separate terminal: `make tunnel` (runs `scripts/tunnel.py`, which starts the `api` → :8000 and `voice` → :8001 tunnels from `infra/ngrok/ngrok.yml`).
3. It prints two lines. Put them in `.env`:
   ```
   PUBLIC_API_URL=https://<random>.ngrok-free.app
   PUBLIC_VOICE_WS_URL=wss://<random>.ngrok-free.app
   ```
4. Apply: `make up` (recreates containers with the new env).
5. Check from outside: `curl $PUBLIC_API_URL/health` → `{"status":"ok",...}`.

Where they are used: `PUBLIC_API_URL` builds the Answer URL and webhook URLs; `PUBLIC_VOICE_WS_URL` goes in the `<Stream>` element (Phase 5). Code reads only these variables, never hard-coded hosts, so AWS later is configuration only.

## Notes and safety

- Free ngrok URLs **change on every restart**; repeat steps 3–4 each time.
- Anyone with the URL can reach the exposed services. Until auth exists (Phase 2), keep the tunnel up only while testing and stop it with Ctrl+C. From Phase 5, Plivo webhooks are signature-checked (`X-Plivo-Signature-V3`).
- The free plan's limit on simultaneous endpoints is UNVERIFIED. If ngrok refuses the second tunnel, run one at a time (`ngrok http 8000`) or upgrade.
- The Phase 0.5 spike has its own tunnel on port 7860 (`spikes/plivo-pipecat/README.md`); don't run both on the free plan.
