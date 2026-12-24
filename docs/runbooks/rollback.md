# Runbook: go back to the previous version

**A deploy that fails goes back by itself.** The log then ends with `version … is running again`. You only need this page when the new version started fine but something in it is wrong.

## Go back

GitHub → **Actions → deploy → Run workflow** → action **rollback**, leave the version empty for the previous one.

Or on the server (Session Manager):

```bash
sudo -i
cd /opt/vakta
cat state/history                 # which versions ran, newest last
scripts/prod/rollback.sh          # the previous one
scripts/prod/rollback.sh <version>   # or a certain one
```

It waits for live calls to end (at most 16 minutes), starts the old version and tests it.

## What does not go back

**The database keeps its newest shape.** The old programs work with it as long as the new version only *added* tables or columns. Do not use `deploy.sh` with an old version: it would try to change the database and stop. `rollback.sh` leaves the database alone.

## The data itself is wrong

If a new version damaged data, going back to the old programs does not repair it. Every deploy makes a copy first, with `-deploy` in its name:

```bash
scripts/prod/restore.sh --list
scripts/prod/restore.sh --check <name>
scripts/prod/restore.sh <name>
```

**Everything that happened after that copy is lost** (sign-ups, calls, payments). Read [backup-restore.md](backup-restore.md) first.

## Afterwards

Write down what was wrong and test the fix on your own computer before the next deploy.
