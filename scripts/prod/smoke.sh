#!/usr/bin/env bash
# Is Vakta really working? Checks it from the outside, the way a customer's browser reaches it.
#   scripts/prod/smoke.sh
# Changes nothing and calls nobody. Exit code 0 = everything passed.
#
# Rehearsal only: SMOKE_CONNECT=":443:host:18443 :80:host:18080" (go there instead of the real
# address, curl's --connect-to), SMOKE_INSECURE=1 (accept Caddy's own test certificate).
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
need_env_file

app="$(env_value APP_HOST)" api="$(env_value API_HOST)" voice="$(env_value VOICE_HOST)"
curl_opts=(--silent --show-error --max-time 25)
for target in ${SMOKE_CONNECT:-}; do curl_opts+=(--connect-to "$target"); done
if [[ -n "${SMOKE_INSECURE:-}" ]]; then curl_opts+=(--insecure); fi

failed=0
pass() { log "  ok    $*"; }
fail() {
  log "  FAIL  $*" >&2
  failed=1
}

# expect <what> <status> <url> <text the answer must contain, or ""> [curl options]
expect() {
  local what="$1" want="$2" url="$3" text="$4" out status
  shift 4
  if ! out="$(curl "${curl_opts[@]}" "$@" -w $'\n%{http_code}' "$url" 2>&1)"; then
    fail "$what: ${out//$'\n'/ }"
    return
  fi
  status="${out##*$'\n'}"
  if [[ "$status" != "$want" ]]; then
    fail "$what: answered $status, expected $want"
  elif [[ -n "$text" && "$out" != *"$text"* ]]; then
    fail "$what: the answer does not contain '$text'"
  else
    pass "$what"
  fi
}

# The first time, the https certificates are made only now, which can take a minute or two.
wait_until=$((SECONDS + ${SMOKE_WAIT_S:-180})) told=""
while ((SECONDS < wait_until)); do
  if curl "${curl_opts[@]}" --max-time 5 --output /dev/null "https://$api/health" 2>/dev/null &&
    curl "${curl_opts[@]}" --max-time 5 --output /dev/null "https://$app/" 2>/dev/null &&
    curl "${curl_opts[@]}" --max-time 5 --output /dev/null "https://$voice/health" 2>/dev/null; then break; fi
  if [[ -z "$told" ]]; then log "waiting for https (about 3 minutes at most)"; told=1; fi
  sleep 5
done

log "checking https://$app"
expect "api is up" 200 "https://$api/health" '"api"'
expect "api reaches Postgres and Redis" 200 "https://$api/ready" '"ok"'
# The first heartbeat of the background jobs comes about a minute after they start.
wait_until=$((SECONDS + ${SMOKE_JOBS_WAIT_S:-150}))
while ((SECONDS < wait_until)) &&
  ! curl "${curl_opts[@]}" --fail --output /dev/null "https://$api/health/all" 2>/dev/null; do sleep 5; done
expect "background jobs run and the voice program answers the api" 200 "https://$api/health/all" '"ok"'
expect "website opens" 200 "https://$app/" 'id="root"'
expect "website pages open directly" 200 "https://$app/login" 'id="root"'
expect "voice program is up" 200 "https://$voice/health" "voice-engine"
expect "private routes are closed (api)" 404 "https://$api/internal/v1/voice-sessions" "" -X POST
expect "private routes are closed (voice)" 404 "https://$voice/internal/v1/voice-sessions" ""
expect "sign-in is required" 401 "https://$api/api/v1/campaigns" ""
expect "http goes to https" 308 "http://$app/" ""

page="$(curl "${curl_opts[@]}" -i "https://$app/" 2>/dev/null || true)"
if grep -qi '^strict-transport-security:' <<<"$page"; then
  pass "browsers are told to always use https"
else
  fail "the Strict-Transport-Security header is missing"
fi

# The website must talk to this api, not to somebody's laptop: the address is built into it.
built_for_us=""
while read -r script; do
  body="$(curl "${curl_opts[@]}" "https://$app$script" 2>/dev/null || true)"
  if [[ "$body" == *"https://$api"* ]]; then built_for_us=1; fi
done < <(grep -oE '/assets/[^"]+\.js' <<<"$page" || true)
if [[ -n "$built_for_us" ]]; then
  pass "website was built for https://$api"
else
  fail "the website was not built for https://$api (VITE_API_BASE_URL)"
fi

for service in postgres redis api worker worker-slow beat voice-engine web caddy; do
  id="$(dc ps -q "$service")"
  state=missing
  if [[ -n "$id" ]]; then state="$(docker inspect -f '{{.State.Health.Status}}' "$id")"; fi
  if [[ "$state" == healthy ]]; then pass "$service is healthy"; else fail "$service is $state"; fi
done

if ((failed)); then die "the smoke test failed"; fi
log "everything works"
