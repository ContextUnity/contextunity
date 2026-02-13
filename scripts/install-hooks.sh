#!/usr/bin/env bash
# Install Git hooks for ContextUnity monorepo.
# Run once after clone: ./scripts/install-hooks.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOOKS_DIR="$REPO_ROOT/.git/hooks"
SRC_DIR="$REPO_ROOT/scripts/hooks"

echo "Installing Git hooks..."

for hook in "$SRC_DIR"/*; do
    hook_name=$(basename "$hook")
    target="$HOOKS_DIR/$hook_name"

    cp "$hook" "$target"
    chmod +x "$target"
    echo "  ✓ $hook_name"
done

echo "Done! Hooks installed to .git/hooks/"
