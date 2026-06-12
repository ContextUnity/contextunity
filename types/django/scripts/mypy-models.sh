#!/usr/bin/env bash
# Local ORM model slice: mypy + django-stubs plugin (not CI).
# Required env: DJANGO_SETTINGS_MODULE
# Optional env: MYPY_CONFIG (default: repo types/django/mypy.models.base.ini)
# Optional env: PYTHONPATH (commerce: src:.)
# Usage: DJANGO_SETTINGS_MODULE=contextmed.settings ./mypy-models.sh src/core/models
set -euo pipefail

if [[ -z "${DJANGO_SETTINGS_MODULE:-}" ]]; then
  echo "DJANGO_SETTINGS_MODULE is required" >&2
  exit 1
fi

if (($# < 1)); then
  echo "usage: DJANGO_SETTINGS_MODULE=... $0 <model-path>..." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TYPES_DJANGO="$(cd "$SCRIPT_DIR/.." && pwd)"
CONFIG="${MYPY_CONFIG:-$TYPES_DJANGO/mypy.models.base.ini}"

if [[ -x ".venv/bin/uv" ]]; then
  UV=".venv/bin/uv run"
elif command -v uv &>/dev/null; then
  UV="$(command -v uv) run"
else
  UV="mypy"
fi

exec $UV mypy --config-file "$CONFIG" "$@"
