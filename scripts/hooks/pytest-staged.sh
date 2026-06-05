#!/usr/bin/env bash
# Run pytest for workspace areas touched by staged files (pre-commit).
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

mapfile -t STAGED < <(git diff --cached --name-only --diff-filter=ACMRT || true)
if ((${#STAGED[@]} == 0)); then
  exit 0
fi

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
  esac
done

if ((${#TEST_DIRS[@]} == 0)) && ((RUN_COMMERCE == 0)); then
  exit 0
fi

if [[ -x "$REPO_ROOT/.venv/bin/uv" ]]; then
  UV="$REPO_ROOT/.venv/bin/uv run"
elif command -v uv &>/dev/null; then
  UV="$(command -v uv) run"
else
  echo "uv not found" >&2
  exit 1
fi

if ((${#TEST_DIRS[@]} > 0)); then
  PATHS=("${!TEST_DIRS[@]}")
  echo "▶ pytest (staged areas): ${PATHS[*]}"
  $UV --all-packages pytest "${PATHS[@]}" -q --tb=line --strict-markers
fi

if ((RUN_COMMERCE == 1)); then
  echo "▶ pytest (commerce): extensions/commerce/tests"
  (
    cd "$REPO_ROOT/extensions/commerce"
    $UV pytest tests -q --tb=line --strict-markers
  )
fi
