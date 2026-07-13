#!/usr/bin/env bash
# Full pytest gate: unit/inproc + live Postgres in one run (no manual DSN).
# Used by pre-push. Safe to run directly from monorepo root.
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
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

# Gates always require live Postgres (Compose auto-start).
export CU_REQUIRE_LIVE="${CU_REQUIRE_LIVE:-1}"
cu_prepare_test_env "$REPO_ROOT"

_run_commerce() {
  echo "▶ pytest (commerce Django contract guards)..."
  (
    cd "$REPO_ROOT/extensions/commerce"
    "${UV[@]}" pytest \
      tests/test_django_imports.py \
      tests/test_django_typing_runtime.py \
      tests/test_orm_contracts.py \
      -q --tb=line --strict-markers
  )
}

_run_host_main() {
  echo "▶ pytest (root + packages + services; local + live)..."
  "${UV[@]}" --all-packages pytest \
    tests/ \
    packages/*/tests/ \
    services/*/tests/ \
    -q --tb=line --strict-markers "$@"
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
    -q --tb=line --strict-markers "$@"
  _run_commerce
elif [[ "${CU_TEST_POSTGRES_MODE}" == "host" ]]; then
  _run_host_main "$@"
  _run_commerce
else
  echo "▶ pytest (unit/inproc only — live Postgres not available)..."
  _run_host_main "$@"
  _run_commerce
fi

echo "✅ pytest gate passed (mode=${CU_TEST_POSTGRES_MODE})"
