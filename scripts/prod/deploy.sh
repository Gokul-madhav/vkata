#!/usr/bin/env bash
# Install one version of Vakta on this server.
#   scripts/prod/deploy.sh <tag>            the image tag the deploy workflow pushed
#   scripts/prod/deploy.sh <tag> --check    only the checks; changes nothing
#
# Order: checks -> download -> try the settings -> database copy -> wait for a moment without
# calls -> database changes -> stop the voice program -> start -> smoke test. Incoming calls are
# not answered between the last stop and the start. If anything fails once the running version
# was touched, the previous version is started again.
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
here="$(dirname "${BASH_SOURCE[0]}")"

tag="${1:-}" option="${2:-}"
[[ -n "$tag" ]] || die "which version? use: deploy.sh <tag>"
check_tag "$tag"
[[ -z "$option" || "$option" == --check ]] || die "unknown option $option"

# ---- 1. checks: nothing is changed yet ----
log "checking this server"
need_env_file
for tool in docker aws curl flock; do
  command -v "$tool" >/dev/null || die "$tool is not installed"
done
docker info >/dev/null 2>&1 || die "Docker is not running"
mode="$(stat -c %a "$VAKTA_ENV_FILE")"
[[ "$mode" == *00 ]] || die "other users can read the settings: chmod 600 $VAKTA_ENV_FILE"
left="$(grep -E '^[A-Z0-9_]+=.*CHANGE_ME' "$VAKTA_ENV_FILE" | cut -d= -f1 | tr '\n' ' ' || true)"
[[ -z "$left" ]] || die "still to fill in: $left"
for key in POSTGRES_PASSWORD APP_DB_PASSWORD REDIS_PASSWORD; do
  [[ "$(env_value "$key")" =~ ^[A-Za-z0-9_-]{24,}$ ]] ||
    die "$key must be 24 or more letters and numbers (openssl rand -hex 32)"
done
# A version built without the company details (GitHub variable TEST_SERVER) is for a private test
# server only: no real customers, no real payments.
if [[ -f "$VAKTA_HOME/infra/prod/test-server" ]]; then
  [[ "$(env_value ENVIRONMENT)" == staging ]] ||
    die "this is a test version: set ENVIRONMENT=staging, or fill in the company details and remove the GitHub variable TEST_SERVER"
  [[ "$(env_value DIAL_ALLOWLIST)" =~ \+[0-9]{10,15} ]] ||
    die "a test server needs DIAL_ALLOWLIST: the only phone numbers it may ring, such as +919876543210"
  [[ "$(env_value RAZORPAY_KEY_ID)" != rzp_live_* ]] || die "a test server must not take real payments: remove the live Razorpay keys"
fi
take_lock 0
export IMAGE_TAG="$tag"
dc config --quiet || die "the settings file is not complete (see the line above)"
free_mb="$(df -Pm "$VAKTA_STATE" | awk 'NR==2 {print $4}')"
((free_mb > 6000)) || die "only $free_mb MB of disk is free; at least 6000 needed"

log "downloading version $tag"
pull_images || die "version $tag could not be downloaded. Nothing was changed."

# The programs refuse unsafe settings. Ask them now, while the old version still runs.
log "trying the settings with the new version"
dc run --rm --no-deps -T api python -c 'from app.core.settings import ApiSettings; ApiSettings()' ||
  die "the api refuses these settings (the reason is above). Nothing was changed."
dc run --rm --no-deps -T voice-engine python -c \
  'from voice_engine.settings import VoiceSettings; VoiceSettings()' ||
  die "the voice program refuses these settings (the reason is above). Nothing was changed."
if [[ "$option" == --check ]]; then
  log "all checks passed. Nothing was changed."
  exit 0
fi

# ---- 2. the change ----
running="$(current_tag)"
undo() {
  local code=$?
  trap - EXIT
  if ((code == 0)); then exit 0; fi
  if [[ "$running" == none ]]; then
    warn "the first deploy failed. To see why: scripts/prod/dc.sh logs --tail 100"
    exit "$code"
  fi
  warn "version $tag failed: starting $running again"
  export IMAGE_TAG="$running"
  # With the old version's own files, not the new ones.
  old="$VAKTA_BASE/scripts/prod"
  if "$old/dc.sh" up -d --wait --wait-timeout 300 && "$old/smoke.sh"; then
    warn "version $running is running again. Version $tag was NOT installed."
  else
    warn "GOING BACK ALSO FAILED. Vakta may be down: docs/runbooks/incident.md"
  fi
  exit "$code"
}

if [[ "$running" == none ]]; then activate_release; fi # nothing to go back to
if [[ "$running" != none ]]; then "$here/backup.sh" deploy; fi
trap undo EXIT
if [[ "$running" != none ]]; then wait_for_quiet; fi
# The old version still runs: it works with a newer database (rollback.md relies on that too).
log "applying database changes"
dc up -d --wait postgres redis
dc run --rm -T migrate
closed=$SECONDS
if [[ "$running" != none ]]; then stop_voice; fi
log "starting version $tag"
dc up -d --wait --wait-timeout 300 --remove-orphans
log "incoming calls were not answered for $((SECONDS - closed)) seconds"
"$here/smoke.sh"
trap - EXIT
activate_release

if [[ "$running" != "$tag" && "$running" != none ]]; then
  echo "$running" >"$VAKTA_STATE/previous_tag"
fi
echo "$tag" >"$VAKTA_STATE/current_tag"
printf '%s %s\n' "$(date -u +%FT%TZ)" "$tag" >>"$VAKTA_STATE/history"
log "version $tag is live"
