#!/usr/bin/env bash
# Go back to the version that ran before (deploy.sh does this by itself when a deploy fails).
#   scripts/prod/rollback.sh          the previous version
#   scripts/prod/rollback.sh <tag>    a certain version
#
# Only the programs go back. The database keeps its newest shape: older versions work with it as
# long as migrations only add things. If the data itself is wrong, see docs/runbooks/rollback.md.
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
need_env_file
take_lock 0

running="$(current_tag)"
# Use the files that belong to the older version, if they are still on this server.
if [[ -n "${1:-$(previous_tag)}" && -x "$VAKTA_BASE/releases/${1:-$(previous_tag)}/scripts/prod/rollback.sh" &&
  "$VAKTA_HOME" != "$VAKTA_BASE/releases/${1:-$(previous_tag)}" ]]; then
  exec "$VAKTA_BASE/releases/${1:-$(previous_tag)}/scripts/prod/rollback.sh" "${1:-$(previous_tag)}"
fi
target="${1:-$(previous_tag)}"
[[ -n "$target" ]] || die "there is no previous version yet"
check_tag "$target"
[[ "$target" != "$running" ]] || die "$target is already the running version"

export IMAGE_TAG="$target"
log "going back from $running to $target"
pull_images || die "version $target could not be downloaded. Nothing was changed."
back() {
  local code=$?
  trap - EXIT
  if ((code == 0)); then exit 0; fi
  warn "going back to $target failed: starting $running again"
  export IMAGE_TAG="$running"
  if "$VAKTA_BASE/scripts/prod/dc.sh" up -d --wait --wait-timeout 300; then
    warn "version $running is running again. Nothing was changed."
  else
    warn "THAT ALSO FAILED. Vakta may be down: docs/runbooks/incident.md"
  fi
  exit "$code"
}
trap back EXIT
drain_calls
dc up -d --wait --wait-timeout 300
"$(dirname "${BASH_SOURCE[0]}")/smoke.sh"
trap - EXIT
activate_release
echo "$running" >"$VAKTA_STATE/previous_tag"
echo "$target" >"$VAKTA_STATE/current_tag"
printf '%s %s (rollback)\n' "$(date -u +%FT%TZ)" "$target" >>"$VAKTA_STATE/history"
log "version $target is running"
