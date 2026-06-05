#!/usr/bin/env bash
# Build a per-service mirror commit message from path-filtered git log.
# Usage: mirror-commit-message.sh <service-display-name> <path1> [path2...]
# Writes multiline "msg" to GITHUB_OUTPUT.
set -euo pipefail

SERVICE_NAME="$1"
shift
PATHS=("$@")

BEFORE="${GITHUB_EVENT_BEFORE:-}"
AFTER="${GITHUB_SHA:-}"

if [[ -z "$BEFORE" || "$BEFORE" == "0000000000000000000000000000000000000000" ]]; then
  mapfile -t ENTRIES < <(git log -1 --format='%s')
else
  mapfile -t ENTRIES < <(git log "${BEFORE}..${AFTER}" --format='%s' -- "${PATHS[@]}" 2>/dev/null || true)
fi

if [[ ${#ENTRIES[@]} -eq 0 || -z "${ENTRIES[0]:-}" ]]; then
  mapfile -t ENTRIES < <(git log -1 --format='%s')
fi

{
  echo "msg<<EOF"
  echo "Sync ${SERVICE_NAME}"
  echo ""
  for entry in "${ENTRIES[@]}"; do
    echo "- ${entry}"
  done
  echo ""
  echo "Synced from ORIGIN_COMMIT"
  echo "EOF"
} >> "${GITHUB_OUTPUT}"
