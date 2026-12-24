#!/usr/bin/env bash
# Put a database copy back.
#   scripts/prod/restore.sh --list                 show the copies in S3
#   scripts/prod/restore.sh --check <name|latest>  try a copy; the live data is not touched
#   scripts/prod/restore.sh <name|latest>          replace the live data (asks first; --yes skips)
#
# The copy is loaded beside the live database and checked, and only then takes its place. The old
# database is kept under another name. Campaigns come back PAUSED: people who were called after
# the copy was made would otherwise be called again.
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
need_env_file

mode=replace yes="" name=""
for arg in "$@"; do
  case "$arg" in
    --list) mode=list ;;
    --check) mode=check ;;
    --yes) yes=1 ;;
    -*) die "unknown option $arg" ;;
    *) name="$arg" ;;
  esac
done
bucket="$(env_value BACKUP_BUCKET)" region="$(env_value AWS_REGION)"
db="$(env_value POSTGRES_DB)" owner="$(env_value POSTGRES_USER)"

copies() { # "date time size name", oldest first
  aws s3 ls --recursive --region "$region" "s3://$bucket/postgres/" |
    awk '$4 ~ /\.dump$/ { sub(/.*\//, "", $4); print $1, $2, $3, $4 }' | sort -k 4
}
if [[ "$mode" == list ]]; then
  copies
  exit 0
fi
[[ -n "$name" ]] || die "which copy? use restore.sh --list, then restore.sh <name>, or 'latest'"
take_lock 0
if [[ "$name" == latest ]]; then
  name="$(copies | awk 'END { print $4 }')"
fi
[[ "$name" =~ ^vakta-[A-Za-z0-9-]+\.dump$ ]] || die "'$name' is not the name of a copy"

umask 077
file="$VAKTA_STATE/restore.dump"
log "fetching $name"
aws s3 cp --region "$region" --only-show-errors "s3://$bucket/$(copy_key "$name")" "$file"

dc up -d --wait postgres
stamp="$(date -u +%Y%m%d%H%M%S)"
new="restore_$stamp"
stopped=""
finish() {
  local code=$?
  dc exec -T postgres dropdb -U "$owner" --if-exists "$new" >/dev/null 2>&1 || true
  if [[ -n "$stopped" ]]; then
    warn "the restore did not finish: starting Vakta again"
    dc up -d --wait || true
  fi
  exit "$code"
}
trap finish EXIT

log "loading it into a new database beside the live one"
# On a new server the app's own database user does not exist yet. psql quotes the password.
psql_owner postgres -v pw="$(env_value APP_DB_PASSWORD)" <<'SQL'
SELECT 'CREATE ROLE app_user LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') \gexec
ALTER ROLE app_user LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'pw';
SQL
dc exec -T postgres createdb -U "$owner" "$new"
dc exec -T postgres pg_restore -U "$owner" -d "$new" --exit-on-error <"$file" ||
  die "this copy could not be loaded (the reason is above). The live data was not changed."

summary() {
  psql_owner "$1" -At <<'SQL'
SELECT format('migration %s, %s businesses, %s calls, last call %s',
  (SELECT version_num FROM alembic_version), (SELECT count(*) FROM organizations),
  (SELECT count(*) FROM calls), (SELECT max(created_at) FROM calls));
SQL
}
log "the copy has:      $(summary "$new")"
if [[ "$mode" == check ]]; then
  log "the copy is good. Nothing was changed."
  exit 0
fi
log "the live data has: $(summary "$db" 2>/dev/null || echo 'nothing yet')"

if [[ -z "$yes" ]]; then
  [[ -t 0 ]] || die "not started from a terminal: add --yes if you are sure"
  read -r -p "Replace the live data with this copy? Type RESTORE: " answer
  [[ "$answer" == RESTORE ]] || die "nothing was changed"
fi

stopped=1
drain_calls
dc stop worker worker-slow api
psql_owner "$new" <<'SQL'
UPDATE campaigns SET status = 'paused', updated_at = now() WHERE status IN ('running', 'scheduled');
SQL
# Jobs waiting in Redis belong to the old data. The stored data decides what still has to be done.
dc up -d --wait redis
dc exec -T redis redis-cli flushall >/dev/null

old="before_restore_$stamp"
psql_owner postgres -v db="$db" -v old="$old" -v new="$new" >/dev/null <<'SQL'
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN (:'db', :'new');
BEGIN;
ALTER DATABASE :"db" RENAME TO :"old";
ALTER DATABASE :"new" RENAME TO :"db";
COMMIT;
SQL
if [[ "$(current_tag)" != none ]]; then
  # A copy from before a database change needs that change again. A copy from a newer version
  # than the one that runs (after a rollback) is left as it is: older versions work with it.
  version="$(psql_owner "$db" -At <<<'SELECT version_num FROM alembic_version')"
  if dc run --rm --no-deps -T migrate alembic show "$version" >/dev/null 2>&1; then
    log "bringing the copy up to date with this version"
    dc run --rm -T migrate
  else
    warn "the copy ($version) is from a newer version than the one running: not changed"
  fi
  log "starting Vakta on the restored data"
  dc up -d --wait
fi
stopped=""
trap - EXIT
if [[ "$(current_tag)" != none ]]; then "$(dirname "${BASH_SOURCE[0]}")/smoke.sh"; fi
log "restored. Campaigns are paused: check them, then resume them in the app."
log "The old data is still there, as the database '$old' (docs/runbooks/backup-restore.md)."
