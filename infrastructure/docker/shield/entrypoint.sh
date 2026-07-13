#!/bin/sh
# Ensure SHIELD_MASTER_KEY exists (env, or generate once into a volume file).
set -eu

KEY_FILE="${SHIELD_MASTER_KEY_FILE:-/data/shield/master.key}"

if [ -z "${SHIELD_MASTER_KEY:-}" ]; then
  if [ -f "$KEY_FILE" ]; then
    SHIELD_MASTER_KEY=$(cat "$KEY_FILE")
  else
    mkdir -p "$(dirname "$KEY_FILE")"
    SHIELD_MASTER_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
    umask 077
    printf '%s\n' "$SHIELD_MASTER_KEY" >"$KEY_FILE"
    echo "Generated SHIELD_MASTER_KEY -> $KEY_FILE"
  fi
  export SHIELD_MASTER_KEY
fi

exec "$@"
