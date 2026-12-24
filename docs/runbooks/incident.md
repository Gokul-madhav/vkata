# Runbook: something is wrong

On the server: Session Manager → `sudo -i` → `cd /opt/vakta`.

## First five minutes

**1. Could it be calling people wrongly?** (wrong people, wrong hours, wrong words) Stop dialling first, ask later:

```bash
scripts/prod/dc.sh stop beat              # no new campaign calls; calls in progress go on
scripts/prod/dc.sh stop voice-engine      # also ends live calls, within 16 minutes
```

To cut live calls **now**, end them in the Plivo console, or run `scripts/prod/dc.sh kill voice-engine`.

**2. What works and what does not?**

```bash
scripts/prod/smoke.sh        # checks everything; the FAIL lines tell you where to look
scripts/prod/dc.sh ps        # each program should say (healthy)
free -m; df -h /             # memory and disk
```

**3. What do the programs say?**

```bash
scripts/prod/dc.sh logs --since 15m api worker worker-slow voice-engine | grep -E '"level": "(ERROR|CRITICAL)"' | tail -20
```

Older logs: AWS console → CloudWatch → Log groups → `/vakta-production/programs` (30 days).

## What you see, what to do

| What you see | Do this |
|---|---|
| Problems started right after a deploy | [rollback.md](rollback.md) |
| One program is `unhealthy` or restarts all the time | `scripts/prod/dc.sh logs --tail 50 <name>`, then `scripts/prod/dc.sh restart <name>` (**not** `voice-engine` while people are on calls) |
| An alarm email about calls, Plivo, Sarvam or Claude | [provider-outage.md](provider-outage.md), "An alarm email came" |
| Calls fail, or are silent | [provider-outage.md](provider-outage.md), then [stuck-calls.md](stuck-calls.md) |
| Browser says the certificate is not valid | `scripts/prod/dc.sh logs --tail 50 caddy`. Usually DNS no longer points at the server |
| Disk almost full | `docker image prune -a` removes old versions. Never delete volumes. Then make the disk bigger (below) |
| Memory alarm | `docker stats --no-stream` shows who uses it. Lower `PROVIDER_MAX_CONCURRENT`, or set `instance_type = "t4g.large"` in Terraform (a few minutes' stop) |
| Redis does not start, log says `Bad file format` | [redis-recovery.md](redis-recovery.md), "On the live server" |
| The server does not answer at all | EC2 console → the server → **Reboot**. The programs start by themselves. If it is gone: [backup-restore.md](backup-restore.md), "The server is gone" |

Never run `docker compose down -v`: it deletes the database.

## Make the disk bigger

It can grow while everything runs, but never shrink again. AWS allows one change in 6 hours.

1. CloudShell, in the Terraform folder ([deploy.md](deploy.md), steps 2 and 3): set `disk_gb = 60` (or more) in `terraform.tfvars`, then `terraform plan`. It must say `1 to change, 0 to destroy`. Then `terraform apply`.
2. EC2 console → **Volumes**: wait until the state is `optimizing` or `completed`.
3. The disk is bigger now, but the server does not use the new space yet. On the server:
   ```bash
   lsblk                        # the disk (nvme0n1) shows the new size, its part nvme0n1p1 still the old one
   growpart /dev/nvme0n1 1      # makes the part as big as the disk
   xfs_growfs /                 # makes the file system as big as the part
   df -h /                      # shows the new size
   ```

## Somebody may have got in, or a key leaked

1. Stop dialling (above).
2. **Make new keys where they were made** (Plivo, Anthropic, Sarvam, OpenAI, Razorpay, mail) and delete the old ones there. Changing only the settings file does not switch off a leaked key.
3. Change `JWT_SECRET` and `INTERNAL_SERVICE_SECRET` as below: everybody is signed out.
4. Keep the evidence: make a snapshot of the disk (EC2 → Volumes → Create snapshot) before you repair anything.
5. If customers' or callers' personal data was seen by somebody else, Indian law (DPDP Act, CERT-In rules) has reporting duties with short deadlines, **6 hours** for CERT-In. Call your lawyer at once.

## Change a password or key

Edit `/opt/vakta/.env.production`, then install the running version again:

```bash
scripts/prod/deploy.sh "$(cat state/current_tag)" && scripts/prod/env-sync.sh push
```

Three of them need more:

- **`APP_DB_PASSWORD` or `POSTGRES_PASSWORD`**: the database must learn it too, right after you edit the file and before you run `deploy.sh`. `\password` asks for the new password twice:
  ```bash
  scripts/prod/dc.sh exec postgres psql -U vakta vakta -c '\password app_user'   # or: '\password vakta'
  ```
- **`ENCRYPTION_KEYS`**: put the new key **in front of** the old one, with a comma: `new,old`. Never remove the old one while customers have saved secrets.
- **Plivo token**: calls in progress lose their status messages. Do it when nobody is calling.

## Afterwards

Start dialling again with `scripts/prod/dc.sh up -d --wait`, run `scripts/prod/smoke.sh`, and place one test call. Write down when it began, who was affected, the cause, and what will stop it next time. Tell the customers who were affected.
