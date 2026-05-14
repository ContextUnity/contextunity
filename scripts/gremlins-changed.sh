#!/usr/bin/env bash
# scripts/gremlins-changed.sh — Run mutation testing on changed services only.
#
# Used by pre-commit to run pytest-gremlins with cache against only the
# services/packages that have staged or uncommitted changes.
# Skips if no testable Python code changed.
#
# Usage:
#   scripts/gremlins-changed.sh          # auto-detect (staged → uncommitted → HEAD)
#   scripts/gremlins-changed.sh main     # diff vs branch
set -euo pipefail

REF="${1:-}"

# Map of source directories → test roots
declare -A SERVICE_MAP=(
    ["packages/core"]="packages/core"
    ["services/brain"]="services/brain"
    ["services/router"]="services/router"
    ["services/worker"]="services/worker"
    ["services/shield"]="services/shield"
)

# Find changed Python files: staged → uncommitted → ref
changed_files=""
if [ -z "$REF" ]; then
    changed_files=$(git diff --cached --name-only --diff-filter=ACMR -- '*.py' 2>/dev/null || true)
    if [ -z "$changed_files" ]; then
        changed_files=$(git diff --name-only --diff-filter=ACMR HEAD -- '*.py' 2>/dev/null || true)
    fi
else
    changed_files=$(git diff --name-only --diff-filter=ACMR "$REF" -- '*.py' 2>/dev/null || true)
fi

if [ -z "$changed_files" ]; then
    echo "gremlins: no Python changes, skipping"
    exit 0
fi

targets=()
for svc_path in "${!SERVICE_MAP[@]}"; do
    if echo "$changed_files" | grep -q "^${svc_path}/"; then
        targets+=("${SERVICE_MAP[$svc_path]}")
    fi
done

if [ ${#targets[@]} -eq 0 ]; then
    echo "gremlins: changes outside testable services, skipping"
    exit 0
fi

# Clean up coverage.nano temp files left by gremlins subprocesses
cleanup() {
    find . -maxdepth 3 -name '.coverage.nano.*' -delete 2>/dev/null || true
}
trap cleanup EXIT

exit_code=0
for target in "${targets[@]}"; do
    echo "──── gremlins: ${target} ────"
    uv run pytest \
        --gremlins \
        --gremlin-cache \
        --gremlin-parallel \
        --gremlin-workers=4 \
        --gremlin-batch \
        --gremlin-executor=fork \
        --gremlin-report=console \
        -o "addopts=" \
        -q \
        "${target}/tests/" || exit_code=$?
done

exit $exit_code
