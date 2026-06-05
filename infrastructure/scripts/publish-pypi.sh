#!/bin/bash
# Publish one package to PyPI. Requires twine and PyPI credentials.
# Usage: ./publish-pypi.sh <name> [--test]
#   name: core | cli | brain | router | worker | shield
#   --test: publish to Test PyPI (twine upload -r testpypi)
# Set TWINE_USERNAME, TWINE_PASSWORD (or use token) or rely on twine keyring.
#
# CI uses per-service tags instead — see docs/development/release.md:
#   contextrouter-v0.20.1, contextbrain-v0.15.3, contextcore-v0.8.1, ...

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

SERVICE=""
TEST_PYPI=""
for arg in "$@"; do
  if [ "$arg" = "--test" ]; then
    TEST_PYPI="--repository testpypi"
  else
    SERVICE="$arg"
  fi
done

if [ -z "$SERVICE" ]; then
  echo "Usage: $0 <name> [--test]"
  echo "  name: core, cli, brain, router, worker, shield"
  echo "  CI release tags: contextrouter-v*, contextbrain-v*, contextcore-v*, contextworker-v*, contextunity-cli-v*"
  exit 1
fi

case "$SERVICE" in
  core) PKG_DIR="packages/core" ;;
  cli) PKG_DIR="packages/cli" ;;
  brain|router|worker|shield)
    PKG_DIR="services/$SERVICE"
    ;;
  *)
    echo "Unknown package: $SERVICE"
    echo "  name: core, cli, brain, router, worker, shield"
    exit 1
    ;;
esac

if [ ! -f "$REPO_ROOT/$PKG_DIR/pyproject.toml" ]; then
  echo "Package not found: $PKG_DIR"
  exit 1
fi

cd "$REPO_ROOT/$PKG_DIR"
uv build
if [ -n "$TEST_PYPI" ]; then
  uv run twine upload $TEST_PYPI dist/*
else
  uv run twine upload dist/*
fi
echo "Published $SERVICE ($PKG_DIR) to PyPI"
