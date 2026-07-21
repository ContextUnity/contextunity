#!/usr/bin/env bash
# Install Git hooks: pre-commit (framework) + pre-push (full pytest).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOOKS_DIR="$REPO_ROOT/.git/hooks"
SRC_DIR="$REPO_ROOT/scripts/hooks"

chmod +x \
  "$SRC_DIR/staged-python.sh" \
  "$SRC_DIR/pytest-staged.sh" \
  "$SRC_DIR/pre-push" \
  "$SRC_DIR/run-pytest-gate.sh" \
  "$SRC_DIR/quality-gate.sh" \
  "$SRC_DIR/agent-hints.sh" \
  "$SRC_DIR/lib-test-env.sh"

cp "$SRC_DIR/pre-push" "$HOOKS_DIR/pre-push"
chmod +x "$HOOKS_DIR/pre-push"

if [[ -x "$REPO_ROOT/.venv/bin/uv" ]] || command -v uv &>/dev/null; then
  (cd "$REPO_ROOT" && uv run pre-commit install)
  chmod +x "$HOOKS_DIR/pre-commit" 2>/dev/null || true
else
  echo "⚠ uv not found — run uv sync, then re-run install-hooks.sh" >&2
  exit 1
fi

echo "Installed: pre-commit (.pre-commit-config.yaml), pre-push (unit/inproc gate; live: CU_REQUIRE_LIVE=1)"
