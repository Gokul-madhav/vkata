#!/usr/bin/env bash
# Copy the database to S3. Runs every 6 hours by itself and before every deploy.
#   scripts/prod/backup.sh [scheduled|deploy|manual]
#
# How long copies are kept: S3 itself deletes them (infra/terraform/storage.tf). The first
# scheduled copy of a day is that day's copy: 14 days, like deploy and manual ones. The other
# scheduled ones ("6h"): 2 days.
# This server may add copies but not delete them, so a break-in here cannot wipe the backups.
# The newest copy also stays on the server, in state/last-backup.dump.
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
need_env_file

kind="${1:-manual}"
[[ "$kind" =~ ^(scheduled|deploy|manual)$ ]] || die "use: backup.sh [scheduled|deploy|manual]"
take_lock 1800
today="$(TZ=Asia/Kolkata date +%F)"
if [[ "$kind" == scheduled ]]; then
  kind=daily
  if [[ "$(cat "$VAKTA_STATE/last-daily" 2>/dev/null)" == "$today" ]]; then kind=6h; fi
fi
bucket="$(env_value BACKUP_BUCKET)"
region="$(env_value AWS_REGION)"
[[ -n "$bucket" ]] || die "BACKUP_BUCKET is empty"

umask 077
name="vakta-$(date -u +%Y%m%dT%H%M%SZ)-$kind.dump"
key="$(copy_key "$name")"
part="$VAKTA_STATE/backup-in-progress.dump"

log "copying the database"
dc exec -T postgres pg_dump --format=custom --compress=6 \
  -U "$(env_value POSTGRES_USER)" -d "$(env_value POSTGRES_DB)" >"$part"
# A copy that cannot be read is not a backup.
contents="$(dc exec -T postgres pg_restore --list <"$part")" || die "the copy is not readable"
[[ "$contents" == *"TABLE DATA public calls "* ]] || die "the copy has no calls table"

log "sending it to s3://$bucket/$key"
aws s3 cp --region "$region" --only-show-errors "$part" "s3://$bucket/$key"
size="$(stat -c %s "$part")"
stored="$(aws s3api head-object --region "$region" --bucket "$bucket" --key "$key" \
  --query ContentLength --output text)"
[[ "$stored" == "$size" ]] || die "S3 has $stored bytes, expected $size"
mv -f "$part" "$VAKTA_STATE/last-backup.dump"
if [[ "$kind" == daily ]]; then echo "$today" >"$VAKTA_STATE/last-daily"; fi

# An alarm emails you when this number stops arriving (infra/terraform/monitoring.tf).
if [[ -z "${VAKTA_NO_METRICS:-}" ]]; then
  aws cloudwatch put-metric-data --region "$region" --namespace Vakta \
    --metric-name BackupSucceeded --value 1 || warn "could not report the backup to CloudWatch"
fi
log "backup done: $name ($size bytes)"
