#!/usr/bin/env bash
# Run pytest for workspace areas touched by staged files (pre-commit).
# Auto-prepares live Postgres DSN so staged Brain/live tests are not skipped.
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

# shellcheck source=lib-test-env.sh
source "$REPO_ROOT/scripts/hooks/lib-test-env.sh"

mapfile -t STAGED < <(git diff --cached --name-only --diff-filter=ACMRT || true)
if ((${#STAGED[@]} == 0)); then
  exit 0
fi

# Pre-commit points Git at the outer repository's temporary index. Tests that
# create isolated fixture repositories must resolve their own Git metadata.
unset GIT_INDEX_FILE GIT_DIR GIT_WORK_TREE

declare -A TEST_DIRS=()
RUN_COMMERCE=0

_add_tests() {
  local dir="$1"
  if [[ -d "$REPO_ROOT/$dir" ]]; then
    TEST_DIRS["$dir"]=1
  fi
}

for path in "${STAGED[@]}"; do
  case "$path" in
    packages/*/*)
      _add_tests "packages/$(echo "${path#packages/}" | cut -d/ -f1)/tests"
      ;;
    services/*/*)
      _add_tests "services/$(echo "${path#services/}" | cut -d/ -f1)/tests"
      ;;
    extensions/commerce/*)
      RUN_COMMERCE=1
      ;;
    extensions/*/*)
      _add_tests "extensions/$(echo "${path#extensions/}" | cut -d/ -f1)/tests"
      ;;
    tests/*)
      if [[ "$path" == *.py ]]; then
        _add_tests "$(dirname "$path")"
      else
        _add_tests "$path"
      fi
      ;;
    conftest.py|scripts/hooks/*|infrastructure/docker/*)
      # Env/runner changes affect the full suite surface.
      _add_tests "tests"
      _add_tests "services/brain/tests"
      ;;
  esac
done

if ((${#TEST_DIRS[@]} == 0)) && ((RUN_COMMERCE == 0)); then
  exit 0
fi

if [[ -x "$REPO_ROOT/.venv/bin/uv" ]]; then
  UV=("$REPO_ROOT/.venv/bin/uv" run)
elif command -v uv &>/dev/null; then
  UV=("$(command -v uv)" run)
else
  echo "uv not found" >&2
  exit 1
fi

# Pre-commit should not silently skip live Postgres for Brain/inproc paths.
export CU_REQUIRE_LIVE="${CU_REQUIRE_LIVE:-1}"
cu_prepare_test_env "$REPO_ROOT"

_run_paths_host() {
  local paths=("$@")
  echo "▶ pytest (staged areas): ${paths[*]}"
  "${UV[@]}" --all-packages pytest "${paths[@]}" -q --tb=line --strict-markers
}

if ((${#TEST_DIRS[@]} > 0)); then
  PATHS=("${!TEST_DIRS[@]}")
  if [[ "${CU_TEST_POSTGRES_MODE}" == "network" ]]; then
    echo "▶ pytest (staged, compose network): ${PATHS[*]}"
    bash "$REPO_ROOT/infrastructure/docker/pytest-network.sh" \
      "${PATHS[@]}" -q --tb=line --strict-markers
  else
    _run_paths_host "${PATHS[@]}"
  fi
fi

if ((RUN_COMMERCE == 1)); then
  echo "▶ pytest (commerce): extensions/commerce/tests"
  (
    cd "$REPO_ROOT/extensions/commerce"
    "${UV[@]}" pytest tests -q --tb=line --strict-markers
  )
fi
