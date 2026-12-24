# Runbook: an outside service is down

On the server: `sudo -i`, `cd /opt/vakta`.

## Which one?

```bash
scripts/prod/dc.sh logs --since 15m voice-engine worker worker-slow api | grep -iE 'plivo|sarvam|anthropic|openai|smtp|razorpay' | grep -E 'ERROR|WARNING' | tail -20
```

| Service | Status page | When it is down |
|---|---|---|
| **Plivo** (phone lines) | status.plivo.com | No calls in or out |
| **Sarvam** (hearing and speaking) | sarvam.ai, or their support | Calls connect but are silent, then end |
| **Anthropic / Claude** (thinking) | status.claude.com | Calls switch by themselves to Sarvam's model (`LLM_FALLBACK`). Summaries wait |
| **OpenAI** (searching documents) | status.openai.com | New documents fail to load; answers from documents are missing in calls |
| **Mail service** | your provider | No confirmation or reset emails |
| **Razorpay** | status.razorpay.com | Credits cannot be bought; calls go on |
| **AWS Mumbai** | health.aws.amazon.com | Everything is down |

Often it is not an outage: an empty balance or an expired key looks the same (`401`, `402`, `403` in the log). **Check the account's balance first.**

## An alarm email came

Vakta emails the people in `PLATFORM_ADMIN_EMAILS` when calls start to fail: once per problem, again after 6 hours if it goes on, and once more when it works again (after the first call that went well). It looks every 5 minutes, at what happened on real calls; it never makes a call itself.

| The email says | What happened | Do this |
|---|---|---|
| Plivo **does not accept our key** | The Auth Token was changed, or the account is blocked | Plivo console → copy Auth ID and Auth Token into `/opt/vakta/.env.production`, then the command below |
| Plivo: **no credits left** | The balance is used up; nobody can be called | Plivo console → **Billing → Add credits**, and switch on automatic recharge |
| Sarvam: **no credits left** | The agent cannot speak. Dialling pauses by itself for 5 minutes, again and again, and those people are rung once more later | Sarvam dashboard → add credits. Nothing to restart |
| Sarvam **does not accept our key** | The key was deleted or changed | New key → `SARVAM_API_KEY`, then the command below |
| Claude: **no credits left** | Calls go on with Sarvam's model (`LLM_FALLBACK`); summaries fail | Anthropic console → **Billing → Add credits**, and switch on automatic reload |
| Claude **does not accept our key** | The same | New key → `ANTHROPIC_API_KEY`, then the command below |
| **Many calls are failing** | In 30 minutes at least 5 calls ended and 60% or more of them failed for a technical reason. Busy, no answer and wrong numbers do not count | See "Many calls are failing" |

After changing a key in the settings file:

```bash
scripts/prod/deploy.sh "$(cat state/current_tag)" && scripts/prod/env-sync.sh push
```

Then place one test call to your own phone.

## Many calls are failing

1. `scripts/prod/smoke.sh`: a FAIL line shows which program is not working. Then [incident.md](incident.md).
2. All lines `ok`? Then it is most likely an outside service. Look with the command in "Which one?" above, and at the status pages.
3. Open two or three of the failed calls in the app: each says in plain words why it failed.
4. If people pick up and hear nothing, stop dialling (next section) until it is solved.

## Plivo or Sarvam is down: stop dialling

Otherwise campaigns ring people who then hear nothing.

```bash
scripts/prod/dc.sh stop beat
```

When the service is back, place one test call to your own phone, then:

```bash
scripts/prod/dc.sh up -d --wait
```

Campaigns go on where they were. Calls that failed follow each campaign's own rule for trying again. While `beat` is stopped, stuck calls are not settled, no summaries are made and no webhooks are sent; it all catches up afterwards.

## Claude is down

Calls go on with Sarvam's model, which may sound different. Listen to one. If it is not good enough, stop dialling as above. Summaries are tried three times; for calls where all failed, open the call and ask for the analysis again.

For a long outage, choose another model for everybody in **Vakta admin → providers**.

## Tell your customers

One short message is better than silence: what does not work, since when, that their contacts and campaigns are safe, and when you will write again.
