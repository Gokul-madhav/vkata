# Runbook: database copies, and putting one back

All commands: Session Manager → your server → `sudo -i` → `cd /opt/vakta`.

## What is kept

| Copy | When | Kept |
|---|---|---|
| Whole database, in S3 | every night at 02:30, and before every deploy | 14 days |
| The same, during the day (names end in `-6h`) | 08:30, 14:30 and 20:30 | 2 days |
| The newest one also on the server (`state/last-backup.dump`) | with each copy | until the next |
| Whole disk (AWS snapshot) | every night at 03:30 | 7 days |
| Recordings and uploads | in S3 already; a deleted file can be recovered | 7 days |
| Settings | when you run `env-sync.sh push` | last version |

**The most you can lose is 6 hours.** Before a risky change, or on a busy day, make an extra copy: `scripts/prod/backup.sh manual`.

You get an email (`no-backup`) if 8 hours pass without a good copy. Look why:

```bash
systemctl list-timers vakta-backup.timer
journalctl -u vakta-backup --since yesterday
```

## Practise once a month

This loads the newest copy into a separate database, checks it, and throws it away. Live data and calls are not touched.

```bash
scripts/prod/restore.sh --check latest
```

## Put a copy back

```bash
scripts/prod/restore.sh --list
scripts/prod/restore.sh <name>      # asks you to type RESTORE
```

It waits for live calls to end, swaps the databases and starts Vakta again. If the copy is damaged, the live data stays as it was.

Then do these four things, or people will be harmed by the gap:

1. **Campaigns are paused on purpose.** People called after the copy was made are not marked as called. Compare with Plivo's call log before you press Resume.
2. **"Do not call" requests and erasures made after the copy are back to how they were.** Ask your customers to enter them again before anybody is called.
3. **Payments made after the copy** are missing. Compare with the Razorpay dashboard and give the credits again in **Vakta admin**.
4. The old data is still there as a database named `before_restore_…`. It holds personal data: when you are sure you do not need it, delete it with `scripts/prod/dc.sh exec postgres dropdb -U vakta <that name>`.

## The server is gone

1. CloudShell, in the Terraform folder (runbook [deploy.md](deploy.md), steps 2 and 3): `terraform apply`. It makes a new server with the same address.
2. In a session on the **new** server, get the settings back:
   ```bash
   sudo -i
   cloud-init status --wait     # wait until the server has set itself up
   umask 077
   aws ssm get-parameter --region ap-south-1 --name /vakta/production/env --with-decryption --query Parameter.Value --output text > /opt/vakta/.env.production
   ```
3. Put the new `instance_id` in the GitHub variable `AWS_INSTANCE_ID` and run the **deploy** workflow.
4. `cd /opt/vakta && scripts/prod/restore.sh --list`, then `scripts/prod/restore.sh <name>` with the newest copy from **before** the server was lost. Not `latest`: that may already be a copy of the new, empty database.

The old server's disk is not deleted with it. If the newest copy is too old, a newer one may still be on that disk: next section.

## Get something back from a disk copy

Only when S3 cannot help: the copies there are missing or damaged, or the settings were never sent with `env-sync.sh push`. A disk copy (snapshot) is from 03:30, so it is usually **older** than the copies in S3.

1. EC2 console → **Snapshots** → the newest one named `vakta-production` → **Actions → Create volume from snapshot**. Choose the **same Availability Zone** as the server (EC2 → Instances → the server → Networking). For the disk of a lost server skip this: it is already there under **Volumes**, "Available".
2. **Volumes** → that volume → **Actions → Attach volume** → the server, device `/dev/sdf`.
3. On the server, open it for reading only:
   ```bash
   sudo -i
   lsblk                        # the new disk is the one without a mount point, for example nvme1n1
   mkdir -p /mnt/old
   mount -o ro,norecovery,nouuid /dev/nvme1n1p1 /mnt/old
   ls -la /mnt/old/opt/vakta /mnt/old/opt/vakta/state
   ```
4. Take what you need. The settings:
   ```bash
   install -m 600 /mnt/old/opt/vakta/.env.production /opt/vakta/.env.production
   ```
   The last database copy on that disk (give it its own date in the name, then put it back as above):
   ```bash
   cd /opt/vakta
   bucket=$(grep ^BACKUP_BUCKET= .env.production | cut -d= -f2)
   aws s3 cp /mnt/old/opt/vakta/state/last-backup.dump "s3://$bucket/postgres/vakta-from-old-disk-manual.dump"
   scripts/prod/restore.sh --check vakta-from-old-disk-manual.dump
   scripts/prod/restore.sh vakta-from-old-disk-manual.dump
   ```
5. `umount /mnt/old`, then in the console **Detach volume** and, when all is well, **Delete volume**: it costs money and holds personal data.

These steps were written from AWS's documentation and have not been tried on a real server yet. Practise them once before you have customers.
