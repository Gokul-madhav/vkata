# Runbook: calls that seem stuck

**Usually you do nothing.** Every 60 seconds Vakta asks Plivo about calls that went quiet, and settles them:

| The call | What happens by itself |
|---|---|
| quiet for 2 minutes | Plivo is asked. Ended there = ended here, with the right result |
| answered, but the agent's sound never started | hung up after 90 seconds |
| dialled, and Plivo never told us anything | `failed` after 15 minutes, **never dialled again**: the phone may have rung |
| running far longer than the agent's limit | hung up |

So wait 15 minutes. If a call is still open then, go on.

## 1. Is the part that settles calls running?

On the server (`sudo -i`, `cd /opt/vakta`):

```bash
scripts/prod/dc.sh ps beat worker worker-slow        # both (healthy)?
scripts/prod/dc.sh restart worker worker-slow beat   # safe: calls in progress go on
```

Wait two minutes. This solves most cases.

## 2. See the open calls

```bash
scripts/prod/dc.sh exec postgres psql -U vakta vakta -c "
SELECT id, status, provider_call_id, date_trunc('second', now() - updated_at) AS quiet_for
FROM calls WHERE status IN ('validating','initiating','ringing','answered','in_progress')
ORDER BY updated_at"
```

Look up `provider_call_id` in the Plivo console (**Voice → Logs**):

- **Plivo says it is live:** a real conversation. Leave it, or hang up in the console.
- **Plivo says it ended:** Vakta cannot reach Plivo, or Plivo's messages do not arrive. Check with `scripts/prod/dc.sh logs --since 30m worker | grep -i plivo`. Wrong keys show as `401`. Check that `https://<API_HOST>/health` opens on your phone.

Do not change `status` by hand in the database. The result, the credits and the campaign's next step all hang on it.

## 3. New calls do not start, but nothing is open

Look in this order:

1. Is it between 9:00 and 21:00, and inside the campaign's own hours?
2. The campaign page: is it paused? Does it give reasons why people are blocked?
3. Billing page: credits left?
4. `scripts/prod/dc.sh exec postgres psql -U vakta vakta -c "SELECT count(*), min(expires_at) FROM call_slots"`: these are the places in use. If there are as many as `PROVIDER_MAX_CONCURRENT` while no call is open, they free themselves within 30 minutes.
5. The Plivo account balance.
