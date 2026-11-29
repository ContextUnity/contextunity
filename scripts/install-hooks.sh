#!/usr/bin/env bash
# Install Git hooks: pre-commit framework + worktree-resolving pre-push.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
HOOKS_DIR="$(git -C "$REPO_ROOT" rev-parse --git-path hooks)"
cat > "$HOOKS_DIR/pre-push" <<'EOF'
#!/usr/bin/env bash
# Resolve the versioned hook from the worktree that Git is pushing.
set -euo pipefail
REPO_ROOT="$(git rev-parse --show-toplevel)"
exec python3 "$REPO_ROOT/scripts/test_gate.py" pre-push
EOF
chmod +x "$HOOKS_DIR/pre-push"

if [[ -x "$REPO_ROOT/.venv/bin/uv" ]] || command -v uv &>/dev/null; then
  (cd "$REPO_ROOT" && uv run pre-commit install -f)
  cat > "$HOOKS_DIR/pre-commit" <<'EOF'
#!/usr/bin/env bash
# Resolve pre-commit from the worktree where Git invoked the shared hook.
set -euo pipefail
REPO_ROOT="$(git rev-parse --show-toplevel)"
HOOKS_DIR="$(git rev-parse --git-path hooks)"
ARGS=(hook-impl --config="$REPO_ROOT/.pre-commit-config.yaml" --hook-type=pre-commit --hook-dir "$HOOKS_DIR" -- "$@")
if [[ -x "$REPO_ROOT/.venv/bin/python" ]]; then
  exec "$REPO_ROOT/.venv/bin/python" -mpre_commit "${ARGS[@]}"
fi
if command -v uv &>/dev/null; then
  exec uv run --project "$REPO_ROOT" python -mpre_commit "${ARGS[@]}"
fi
if command -v pre-commit &>/dev/null; then
  exec pre-commit "${ARGS[@]}"
fi
echo "pre-commit runtime is unavailable for $REPO_ROOT" >&2
exit 1
EOF
  chmod +x "$HOOKS_DIR/pre-commit"
else
  echo "⚠ uv not found — run uv sync, then re-run install-hooks.sh" >&2
  exit 1
fi

echo "Installed: pre-commit/pre-push (staged and changed-owner lightweight suites)"
