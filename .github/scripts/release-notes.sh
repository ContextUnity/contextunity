#!/usr/bin/env bash
# Print release notes to stdout for a monorepo service release tag.
# Uses annotated tag message when present; otherwise the tagged commit body.
set -euo pipefail

TAG="${GITHUB_REF#refs/tags/}"
NOTES="$(git tag -l --format='%(contents)' "${TAG}" 2>/dev/null | sed '/^[[:space:]]*$/d' || true)"

if [[ -z "${NOTES}" ]]; then
  NOTES="$(git log -1 --format='%B' "${GITHUB_SHA}")"
fi

printf '%s\n' "${NOTES}"
