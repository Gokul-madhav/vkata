#!/usr/bin/env bash
# docker compose with the right files and settings, for looking around and for emergencies.
#   scripts/prod/dc.sh ps
#   scripts/prod/dc.sh logs --tail 100 api
#   scripts/prod/dc.sh stop beat        pause all campaign dialling
# `config` is refused because it prints every password; `down` with volumes, because it would
# delete the database.
set -euo pipefail
# shellcheck source=scripts/prod/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
need_env_file
case "${1:-}" in
  config) die "'config' prints every password. Refused." ;;
  down)
    for arg in "$@"; do
      [[ "$arg" != -v* && "$arg" != --volumes* ]] || die "that deletes the database. Refused."
    done
    ;;
esac
dc "$@"
