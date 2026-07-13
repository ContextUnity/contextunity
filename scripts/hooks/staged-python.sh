#!/usr/bin/env bash
# Fast lint/format guard for staged Python files only.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

mapfile -t staged_python < <(
  git diff --cached --name-only --diff-filter=ACMR -- '*.py'
)

if (( ${#staged_python[@]} == 0 )); then
  exit 0
fi

if [[ -x "$REPO_ROOT/.venv/bin/ruff" ]]; then
  ruff=("$REPO_ROOT/.venv/bin/ruff")
elif command -v ruff >/dev/null 2>&1; then
  ruff=(ruff)
else
  echo "ruff is required for staged Python checks; run: uv sync --group dev" >&2
  exit 1
fi

"${ruff[@]}" check --force-exclude "${staged_python[@]}"
"${ruff[@]}" format --check --force-exclude "${staged_python[@]}"
