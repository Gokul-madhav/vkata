#!/usr/bin/env bash
# Tests backup.sh, restore.sh and deploy.sh with pretend `docker` and `aws` programs that only
# write down what they were asked. Needs no Docker and no AWS:
#   bash infra/prod/test/scripts_test.sh        (Linux; CI runs it)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bin" "$work/s3" "$work/home/scripts"
cp -R scripts/prod "$work/home/scripts/prod"
prod="$work/home/scripts/prod"
sed 's/CHANGE_ME/x/; s/^\(POSTGRES\|APP_DB\|REDIS\)_PASSWORD=.*/\1_PASSWORD=aaaaaaaaaaaaaaaaaaaaaaaaaaaa/' \
  infra/prod/.env.production.example >"$work/home/.env.production"
chmod 600 "$work/home/.env.production"
printf '#!/bin/sh\nexit 0\n' >"$prod/smoke.sh"
chmod +x "$prod"/*.sh

cat >"$work/bin/docker" <<'STUB'
#!/usr/bin/env bash
args=" $* "
echo "docker$args" >>"$WORK/calls"
case "$args" in
  *" pg_restore --list "*) echo "TABLE DATA public calls x" ;;
  *" pg_dump "*) echo dump ;;
  *" ps --quiet "*) echo abc ;;
  *"localhost:8000/ready"*)
    n="$(cat "$WORK/live")"
    printf '{"checks":[{"name":"pipecat","detail":"1.0.0"},{"name":"sessions","detail":"%s/5"}]}' "$n"
    if ((n > 0)); then echo $((n - 1)) >"$WORK/live"; fi ;;
esac
STUB
cat >"$work/bin/aws" <<'STUB'
#!/usr/bin/env bash
echo "aws $*" >>"$WORK/calls"
case "$1 $2" in
  "s3 cp") if [[ "${*: -1}" == s3://* ]]; then
      to="$WORK/s3/$(sed 's#^s3://[^/]*/##' <<<"${*: -1}")"
      mkdir -p "$(dirname "$to")" && cp "${*: -2:1}" "$to"
    else touch "${*: -1}"; fi ;;
  "s3 ls") cd "$WORK/s3" && find postgres -type f -printf '2026-01-01 00:00:00 5 %p\n' ;;
  "s3api head-object") echo 5 ;;
esac
STUB
printf '#!/bin/sh\nexit 0\n' >"$work/bin/sleep"
chmod +x "$work/bin"/*
export WORK="$work" PATH="$work/bin:$PATH" VAKTA_NO_METRICS=1
echo 0 >"$work/live"

fail() { echo "FAIL: $*"; exit 1; }
order() { # the lines of the log that contain these words come in this order
  local at=0 line word
  for word in "$@"; do
    line="$(grep -nF -- "$word" "$work/calls" | cut -d: -f1 | awk -v a="$at" '$1 > a' | head -n 1)"
    [[ -n "$line" ]] || fail "'$word' does not come in the expected order"
    at="$line"
  done
}

# The first scheduled copy of a day is kept 14 days, the others go to the 2-day folder.
"$prod/backup.sh" scheduled >/dev/null
"$prod/backup.sh" scheduled >/dev/null
"$prod/backup.sh" deploy >/dev/null
[[ "$(find "$work/s3/postgres" -maxdepth 1 -name '*-daily.dump' | wc -l)" == 1 ]] || fail "daily copy"
[[ "$(find "$work/s3/postgres/6h" -name '*-6h.dump' | wc -l)" == 1 ]] || fail "6-hour copy"
[[ "$(find "$work/s3/postgres" -maxdepth 1 -name '*-deploy.dump' | wc -l)" == 1 ]] || fail "deploy copy"
echo 2020-01-01 >"$work/home/state/last-daily"
sleep 1
rm "$work/s3/postgres/"*-daily.dump
"$prod/backup.sh" scheduled >/dev/null
[[ "$(find "$work/s3/postgres" -maxdepth 1 -name '*-daily.dump' | wc -l)" == 1 ]] || fail "next day"

# "latest" is the newest copy, also when it is a 6-hour one.
echo x >"$work/s3/postgres/6h/vakta-20990101T000000Z-6h.dump"
[[ "$("$prod/restore.sh" --list | tail -n 1)" == *vakta-20990101T000000Z-6h.dump ]] || fail "list"
"$prod/restore.sh" --check latest >/dev/null 2>&1 || fail "check of the newest copy"
grep -q 's3://x/postgres/6h/vakta-20990101T000000Z-6h.dump ' "$work/calls" || fail "newest copy"

# A deploy downloads and checks first, waits while incoming calls are still answered, changes the
# database, and only then stops the voice program.
: >"$work/calls"
echo old >"$work/home/state/current_tag"
echo 2 >"$work/live"
"$prod/deploy.sh" new >/dev/null
order " pull " "ApiSettings()" "VoiceSettings()" pg_dump "stop beat" "localhost:8000/ready" \
  "localhost:8000/ready" "localhost:8000/ready" "migrate" "stop voice-engine" "--remove-orphans"
[[ "$(cat "$work/home/state/current_tag")" == new ]] || fail "the version was not written down"

# Somebody stays on the phone: after the waiting time it goes on (compose lets that call finish).
echo 900000 >"$work/live"
VAKTA_QUIET_WAIT=1 "$prod/deploy.sh" newer >/dev/null
[[ "$(cat "$work/home/state/current_tag")" == newer ]] || fail "a long call blocked the deploy"

# A version for a private test server is refused unless the server can only ring listed numbers and
# takes no real payments.
mkdir -p "$work/home/infra/prod"
touch "$work/home/infra/prod/test-server"
refused() {
  if "$prod/deploy.sh" testing >"$work/out" 2>&1; then fail "a test version was installed without $1"; fi
  grep -q "$1" "$work/out" || fail "the reason does not name $1"
}
echo 0 >"$work/live"
refused ENVIRONMENT=staging
echo ENVIRONMENT=staging >>"$work/home/.env.production"
refused DIAL_ALLOWLIST
echo DIAL_ALLOWLIST=+919876543210 >>"$work/home/.env.production"
echo RAZORPAY_KEY_ID=rzp_live_x >>"$work/home/.env.production"
refused Razorpay
echo RAZORPAY_KEY_ID= >>"$work/home/.env.production"
"$prod/deploy.sh" testing >/dev/null
[[ "$(cat "$work/home/state/current_tag")" == testing ]] || fail "the test version was not installed"
echo "all script tests passed"
