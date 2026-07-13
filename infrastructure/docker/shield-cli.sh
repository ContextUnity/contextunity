#!/usr/bin/env bash
# Run Shield administration against the Compose server's encrypted authority DB.
set -euo pipefail

container="${CU_SHIELD_CONTAINER:-cu-shield}"

if [ "$#" -eq 0 ]; then
  echo "usage: bash infrastructure/docker/shield-cli.sh <shield-cli args>" >&2
  exit 2
fi

exec docker exec "$container" sh -c '
  set -eu
  key_file="${SHIELD_MASTER_KEY_FILE:-/data/shield/master.key}"
  if [ -z "${SHIELD_MASTER_KEY:-}" ]; then
    test -r "$key_file" || {
      echo "Shield master key is unavailable: $key_file" >&2
      exit 2
    }
    SHIELD_MASTER_KEY=$(cat "$key_file")
    export SHIELD_MASTER_KEY
  fi
  exec python -m contextunity.shield.cli "$@"
' shield-cli "$@"
