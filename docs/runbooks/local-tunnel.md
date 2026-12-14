# Runbook: local tunnel for Plivo (ngrok)

Plivo must reach your machine over the internet: the **Answer URL** and webhooks over HTTPS (api), and the **audio stream** over WSS (voice-engine). Locally, ngrok provides both (ADR 0004 #6).

## One-time setup

1. Install ngrok (already installed here: `ngrok version` → 3.39).
2. Log in once: `ngrok config add-authtoken <token from dashboard.ngrok.com>`. `ngrok config check` must report a valid file.
3. **Fixed address (recommended).** A free ngrok account includes one fixed domain. Find it at dashboard.ngrok.com → **Domains** (create it there if the list is empty), and put it in `.env`:
   ```
   NGROK_API_DOMAIN=<your-name>.ngrok-free.app
   ```
   Then one fixed address serves everything, the same on every start, so Plivo, lead-page links, website forms and the incoming-calls setup never need updating. Call audio (`/ws/plivo`) is sent to the voice-engine and everything else to the api: a free account has one domain and every endpoint on it shares it, so the voice-engine runs behind an internal ngrok endpoint (`https://vkata-voice.internal`) and a routing rule on the public one. `PUBLIC_API_URL` and `PUBLIC_VOICE_WS_URL` both use the fixed domain; the script writes them to `.env`.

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

- Without `NGROK_API_DOMAIN`, free ngrok URLs **change on every restart**; repeat steps 3–4 each time (or use `--write-env`, which does it for you). Lead-page links shared before a restart stop working, so set the fixed domain.
- The script keeps the tunnel up: if ngrok stops (Wi-Fi change, laptop sleep), it starts it again after 5 seconds, and with `--write-env` updates `.env` and the services if an address changed. Calls that were in progress when it dropped are lost.
- Anyone with the URL can reach the exposed services. Until auth exists (Phase 2), keep the tunnel up only while testing and stop it with Ctrl+C. From Phase 5, Plivo webhooks are signature-checked (`X-Plivo-Signature-V3`).
- The free plan's limit on simultaneous endpoints is UNVERIFIED. If ngrok refuses the second tunnel, run one at a time (`ngrok http 8000`) or upgrade.
- The Phase 0.5 spike has its own tunnel on port 7860 (`spikes/plivo-pipecat/README.md`); don't run both on the free plan.
