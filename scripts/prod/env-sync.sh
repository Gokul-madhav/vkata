#!/usr/bin/env bash
# Keep a locked copy of the settings file in AWS (Parameter Store, encrypted), so a new server
# can be filled in one step.
#   scripts/prod/env-sync.sh push    server file -> AWS
#   scripts/prod/env-sync.sh pull    AWS -> server file (the old file is kept as .bak)
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
param="${VAKTA_SSM_PARAM:-/vakta/production/env}"
region="${AWS_REGION:-ap-south-1}"
umask 077
mkdir -p "$VAKTA_STATE"
tmp="$VAKTA_STATE/env-sync.tmp" # readable by root only, emptied at the end
trap ': >"$tmp"' EXIT

case "${1:-}" in
  push)
    need_env_file
    # Comments are left out to stay under Parameter Store's 8 KB.
    grep -E '^[A-Z0-9_]+=' "$VAKTA_ENV_FILE" >"$tmp"
    aws ssm put-parameter --region "$region" --name "$param" --type SecureString \
      --tier Intelligent-Tiering --overwrite --value "file://$tmp" >/dev/null
    log "saved to $param"
    ;;
  pull)
    aws ssm get-parameter --region "$region" --name "$param" --with-decryption \
      --query Parameter.Value --output text >"$tmp"
    grep -q '^API_HOST=' "$tmp" || die "$param does not look like a settings file"
    if [[ -f "$VAKTA_ENV_FILE" ]]; then cp -p "$VAKTA_ENV_FILE" "$VAKTA_ENV_FILE.bak"; fi
    cp "$tmp" "$VAKTA_ENV_FILE"
    chmod 600 "$VAKTA_ENV_FILE"
    log "wrote $VAKTA_ENV_FILE"
    ;;
  *) die "use: env-sync.sh push|pull" ;;
esac
