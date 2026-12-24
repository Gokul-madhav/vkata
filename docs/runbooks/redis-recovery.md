# Redis won't start

**What you see:** Redis is `Restarting` in `docker compose ps` (on the live server: `scripts/prod/dc.sh ps`). Nothing is dialled, campaigns don't move, and Plivo callbacks are stored but not processed. The worker log says `Cannot connect to redis`.

**Why:** Redis saves every write to an append-only file (AOF). If Docker or the PC stops suddenly, the last write can be cut in half. Redis then refuses to start, and its log says:

```
Bad file format reading the append only file appendonly.aof.N.incr.aof
```

This happened on 11 Dec 2026. Only the last 1.6 KB (one half-written command) had to be dropped.

## On the live server

Session Manager, then:

```bash
sudo -i
cd /opt/vakta
scripts/prod/dc.sh logs --tail 20 redis        # confirm the "Bad file format" line
scripts/prod/dc.sh stop beat redis

# 1. Back up the Redis data first
docker run --rm -v vakta_redisdata:/data alpine sh -c \
  'mkdir -p /data/backup-$(date +%F) && cp -a /data/appendonlydir /data/backup-$(date +%F)/'

# 2. Let Redis's own tool cut off the broken tail
docker run --rm -v vakta_redisdata:/data -w /data/appendonlydir redis:7.4-alpine \
  sh -c 'echo y | redis-check-aof --fix appendonly.aof.manifest; chown -R 999:1000 /data/appendonlydir'

scripts/prod/dc.sh up -d --wait
scripts/prod/smoke.sh
```

## On your own computer

About 2 minutes, nothing else is lost:

```bash
docker compose logs redis --tail 20       # confirm the "Bad file format" line
docker compose stop redis

# 1. Back up the Redis data first
docker run --rm -v vkata_redisdata:/data alpine sh -c \
  'mkdir -p /data/backup-$(date +%F) && cp -a /data/appendonlydir /data/backup-$(date +%F)/'

# 2. Let Redis's own tool cut off the broken tail (Git Bash on Windows needs MSYS_NO_PATHCONV=1)
MSYS_NO_PATHCONV=1 docker run --rm -v vkata_redisdata:/data -w /data/appendonlydir redis:7.4-alpine \
  sh -c 'echo y | redis-check-aof --fix appendonly.aof.manifest; chown -R 999:1000 /data/appendonlydir'

docker compose up -d redis
docker compose ps redis                    # should say "healthy"
```

**Afterwards:** the worker reconnects by itself. Any Plivo callback stored while Redis was down is processed by `telephony.repair` within 5 minutes. Calls that were in flight are settled by `telephony.reconcile`.
