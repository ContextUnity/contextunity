#!/usr/bin/env bash
# Pytest gate used by pre-push (and manual full-suite runs).
#
# Default (fast push):
#   unit/inproc + commerce contract guards, single-process, NO live Postgres.
#   Live Brain/RLS/storage tests stay skipped even if Compose Postgres is up.
#
# Opt-in live Postgres (when touching DB / RLS / storage parity):
#   CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push
#   → Compose postgres auto-start, BRAIN_TEST_DSN export, live tests execute.
#
# Always serial (one pytest process). xdist was measured: no meaningful wall-clock
# win on unit, and live Postgres races (RLS / shared DB) under -n auto.
set -euo pipefail

# A single async/database test must fail with diagnostics instead of blocking the
# serial gate indefinitely. CI or a deliberately slower local investigation can
# raise this explicit test-only limit.
PYTEST_TIMEOUT_SECONDS="${CU_PYTEST_TIMEOUT_SECONDS:-60}"
if ! [[ "$PYTEST_TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
  echo "CU_PYTEST_TIMEOUT_SECONDS must be a positive integer (got: $PYTEST_TIMEOUT_SECONDS)" >&2
  exit 2
fi

REPO_ROOT="$(git rev-parse --show-toplevel)"
# Hooks export GIT_DIR to the worktree admin dir. Fixture `git init`/`git add README.md`
# would then rewrite this checkout's index instead of the tmp repo.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_COMMON_DIR
cd "$REPO_ROOT"

# shellcheck source=lib-test-env.sh
source "$REPO_ROOT/scripts/hooks/lib-test-env.sh"

unset DJANGO_SETTINGS_MODULE 2>/dev/null || true
unset DJANGO_CONFIGURATION 2>/dev/null || true

if [[ -x "$REPO_ROOT/.venv/bin/uv" ]]; then
  UV=("$REPO_ROOT/.venv/bin/uv" run)
elif command -v uv &>/dev/null; then
  UV=("$(command -v uv)" run)
else
  echo "uv not found" >&2
  exit 1
fi

# Default: unit/inproc only. Live Postgres is opt-in for DB-affecting work.
export CU_REQUIRE_LIVE="${CU_REQUIRE_LIVE:-0}"

if [[ "${CU_REQUIRE_LIVE}" == "1" ]]; then
  cu_prepare_test_env "$REPO_ROOT"
else
  # Force unit/inproc even when Compose Postgres is already reachable.
  # Root conftest.py otherwise auto-exports BRAIN_TEST_DSN and live tests run.
  export CU_DISABLE_AUTO_BRAIN_TEST_DSN=1
  unset BRAIN_TEST_DSN POSTGRES_DSN 2>/dev/null || true
  export CU_TEST_POSTGRES_MODE=none
  echo "▶ unit/inproc gate (live Postgres OFF)"
  echo "  DB/RLS/storage parity?  CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push"
fi

_run_commerce() {
  echo "▶ pytest (commerce Django contract guards)..."
  (
    cd "$REPO_ROOT/extensions/commerce"
    "${UV[@]}" pytest \
      tests/test_django_imports.py \
      tests/test_django_typing_runtime.py \
      tests/test_orm_contracts.py \
      -q --tb=line --strict-markers --timeout="$PYTEST_TIMEOUT_SECONDS"
  )
}

_run_host_main() {
  local label="unit/inproc"
  if [[ "${CU_TEST_POSTGRES_MODE}" == "host" ]]; then
    label="unit/inproc + live Postgres"
  fi
  echo "▶ pytest (root + packages + services; ${label})..."
  "${UV[@]}" --all-packages pytest \
    tests/ \
    packages/*/tests/ \
    services/*/tests/ \
    -q --tb=line --strict-markers --timeout="$PYTEST_TIMEOUT_SECONDS" \
    "$@"
}

if [[ "${CU_TEST_POSTGRES_MODE}" == "network" ]]; then
  # Host cannot reach published Postgres. Run the suite inside the Compose network.
  # Commerce stays on host (Django settings, no Brain DSN).
  echo "▶ pytest via infrastructure/docker/pytest-network.sh (unit + live)..."
  bash "$REPO_ROOT/infrastructure/docker/pytest-network.sh" \
    tests/ \
    packages/core/tests/ \
    packages/cli/tests/ \
    services/brain/tests/ \
    services/router/tests/ \
    services/worker/tests/ \
    services/shield/tests/ \
    services/forge/tests/ \
    -q --tb=line --strict-markers --timeout="$PYTEST_TIMEOUT_SECONDS" \
    "$@"
  _run_commerce
elif [[ "${CU_TEST_POSTGRES_MODE}" == "host" ]]; then
  _run_host_main "$@"
  _run_commerce
else
  _run_host_main "$@"
  _run_commerce
fi

echo "✅ pytest gate passed (mode=${CU_TEST_POSTGRES_MODE} live=${CU_REQUIRE_LIVE})"
