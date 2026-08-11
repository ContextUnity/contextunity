#!/usr/bin/env bash
# Pre-commit quality gate: ruff (fix+format) + basedpyright 0/0 + pytest (staged).
# Combined exit code = sum of bit flags; agent hints on failure.
set -uo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

# shellcheck source=agent-hints.sh
source "$REPO_ROOT/scripts/hooks/agent-hints.sh"

if [[ -x "$REPO_ROOT/.venv/bin/uv" ]]; then
  UV="$REPO_ROOT/.venv/bin/uv run"
elif command -v uv &>/dev/null; then
  UV="$(command -v uv) run"
else
  echo "uv not found" >&2
  exit 1
fi

COMBINED=0

echo "▶ ruff check --fix"
if ! $UV ruff check --fix .; then
  COMBINED=$((COMBINED + 1))
fi

echo "▶ ruff check"
if ! $UV ruff check .; then
  COMBINED=$((COMBINED + 1))
fi

echo "▶ ruff format"
if ! $UV ruff format .; then
  COMBINED=$((COMBINED + 2))
fi

echo "▶ basedpyright (0 errors, 0 warnings; types/django/stubs)"
_agent_hint_pyright_before
_agent_hint_exceptions_before
if ! $UV basedpyright --project pyrightconfig.json --warnings; then
  COMBINED=$((COMBINED + 4))
fi

echo "▶ pytest (staged areas)"
if ! bash "$REPO_ROOT/scripts/hooks/pytest-staged.sh"; then
  COMBINED=$((COMBINED + 8))
fi

if ((COMBINED != 0)); then
  print_agent_hints "$COMBINED"
  exit "$COMBINED"
fi

echo "✅ quality gate passed"
