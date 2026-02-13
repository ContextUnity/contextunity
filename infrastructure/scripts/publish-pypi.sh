#!/bin/bash
# Publish one service package to PyPI. Requires twine and PyPI credentials.
# Usage: ./publish-pypi.sh <service_name> [--test]
#   --test: publish to Test PyPI (twine upload -r testpypi)
# Set TWINE_USERNAME, TWINE_PASSWORD (or use token) or rely on twine keyring.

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
  echo "Usage: $0 <service_name> [--test]"
  echo "  service_name: contextcore, contextbrain, contextrouter, contextworker, contextcommerce, contextshield"
  exit 1
fi

if [ ! -d "$REPO_ROOT/services/$SERVICE" ]; then
  echo "Service not found: services/$SERVICE"
  exit 1
fi

cd "$REPO_ROOT/services/$SERVICE"
uv build
if [ -n "$TEST_PYPI" ]; then
  uv run twine upload $TEST_PYPI dist/*
else
  uv run twine upload dist/*
fi
echo "Published $SERVICE to PyPI"
