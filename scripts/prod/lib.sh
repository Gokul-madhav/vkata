# shellcheck shell=bash
# Shared by the scripts in this folder. Not run by itself.
#
# Files on the server (Terraform's first-boot script creates the folder):
#   /opt/vakta/releases/<tag>/                       each version's infra/prod and scripts/prod
#   /opt/vakta/infra, /opt/vakta/scripts             links to those of the running version
#   /opt/vakta/.env.production                       settings and secrets, only on the server
#   /opt/vakta/state/                                which version runs, the last database copy

# VAKTA_HOME: this version's own files. VAKTA_BASE: what all versions share.
VAKTA_HOME="${VAKTA_HOME:-$(cd -P "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)}"
VAKTA_BASE="$VAKTA_HOME"
if [[ "$VAKTA_HOME" == */releases/* ]]; then VAKTA_BASE="${VAKTA_HOME%/releases/*}"; fi
VAKTA_ENV_FILE="${VAKTA_ENV_FILE:-$VAKTA_BASE/.env.production}"
VAKTA_STATE="${VAKTA_STATE:-$VAKTA_BASE/state}"
VAKTA_PROJECT="${VAKTA_PROJECT:-vakta}"
export VAKTA_ENV_FILE
COMPOSE_FILES=(-f "$VAKTA_HOME/infra/prod/docker-compose.prod.yml")
# A second compose file, for rehearsals only (infra/prod/test/).
if [[ -n "${VAKTA_COMPOSE_EXTRA:-}" ]]; then COMPOSE_FILES+=(-f "$VAKTA_COMPOSE_EXTRA"); fi

log() { printf '%s  %s\n' "$(date '+%H:%M:%S')" "$*"; }
warn() { log "WARNING: $*" >&2; }
die() {
  log "STOPPED: $*" >&2
  exit 1
}

# One value from the env file, without running the file as a script.
env_value() {
  local line
  line="$(grep -E "^$1=" "$VAKTA_ENV_FILE" | tail -n 1 || true)"
  line="${line#*=}"
  line="${line%$'\r'}"
  if [[ "$line" =~ ^\'(.*)\'$ || "$line" =~ ^\"(.*)\"$ ]]; then line="${BASH_REMATCH[1]}"; fi
  printf '%s' "$line"
}

need_env_file() {
  [[ -f "$VAKTA_ENV_FILE" ]] || die "no settings file at $VAKTA_ENV_FILE (docs/runbooks/deploy.md, step 5)"
}

# docker compose for this project. IMAGE_TAG picks the version; without one, the running version.
dc() {
  IMAGE_TAG="${IMAGE_TAG:-$(current_tag)}" docker compose -p "$VAKTA_PROJECT" \
    --env-file "$VAKTA_ENV_FILE" "${COMPOSE_FILES[@]}" "$@"
}

current_tag() { cat "$VAKTA_STATE/current_tag" 2>/dev/null || echo none; }
previous_tag() { cat "$VAKTA_STATE/previous_tag" 2>/dev/null || true; }

# From now on /opt/vakta/scripts and /opt/vakta/infra are this version's.
activate_release() {
  if [[ "$VAKTA_BASE" == "$VAKTA_HOME" ]]; then return; fi
  ln -sfn "$VAKTA_HOME/infra" "$VAKTA_BASE/infra"
  ln -sfn "$VAKTA_HOME/scripts" "$VAKTA_BASE/scripts"
}

check_tag() {
  [[ "$1" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || die "'$1' is not a version name"
}

# One deploy, rollback, backup or restore at a time. The scripts call each other, so a child
# keeps its parent's lock.
take_lock() {
  mkdir -p "$VAKTA_STATE"
  if [[ -n "${VAKTA_LOCKED:-}" ]]; then return; fi
  exec 9>"$VAKTA_STATE/lock"
  flock -w "${1:-0}" 9 || die "another deploy, backup or restore is running"
  export VAKTA_LOCKED=1
}

ecr_login() {
  local registry region
  registry="$(env_value IMAGE_REGISTRY)"
  if [[ "$registry" != *.dkr.ecr.*.amazonaws.com ]]; then return; fi
  region="$(env_value AWS_REGION)"
  aws ecr get-login-password --region "$region" |
    docker login --username AWS --password-stdin "$registry" >/dev/null
}

pull_images() {
  if [[ -n "${VAKTA_SKIP_PULL:-}" ]]; then return; fi # rehearsal: images built on this machine
  ecr_login
  dc --profile ops pull --quiet
}

# Calls the voice program has now, or nothing if it does not say (full, or not running).
live_calls() {
  dc exec -T voice-engine curl -s --max-time 5 http://localhost:8000/ready 2>/dev/null |
    sed -nE 's#.*"detail": ?"([0-9]+)/[0-9]+".*#\1#p' || true
}

# Stop new dialling and wait for a moment without calls. Incoming calls are still answered, so
# nobody who rings meanwhile finds it closed.
wait_for_quiet() {
  log "pausing campaign dialling"
  dc stop beat
  [[ -n "$(dc ps --quiet --status running voice-engine)" ]] || return 0
  log "waiting for a moment without calls (at most ${VAKTA_QUIET_WAIT:=600} seconds)"
  local until=$((SECONDS + VAKTA_QUIET_WAIT))
  while [[ "$(live_calls)" != 0 ]] && ((SECONDS < until)); do sleep 5; done
}

# From here on incoming calls are not answered. The api keeps running: it stores what is said on a
# call that is still going on. Only then does this take long, 16 minutes at most.
stop_voice() {
  log "stopping the voice program (a call still going on may finish)"
  dc stop voice-engine
}

drain_calls() {
  wait_for_quiet
  stop_voice
}

# Where a database copy is kept in S3, by its name. S3 deletes the 6-hour ones after 2 days.
copy_key() {
  case "$1" in
    *-6h.dump) printf 'postgres/6h/%s' "$1" ;;
    *) printf 'postgres/%s' "$1" ;;
  esac
}

psql_owner() { # psql_owner <database> [psql options]; SQL on stdin
  local db="$1"
  shift
  dc exec -T postgres psql -X -q -v ON_ERROR_STOP=1 -U "$(env_value POSTGRES_USER)" -d "$db" "$@"
}
