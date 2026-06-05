#!/usr/bin/env bash
# Verify monorepo release tag matches the package version in pyproject.toml.
# Expects GITHUB_REF=refs/tags/<prefix>-v<semver>.
set -euo pipefail

TAG="${GITHUB_REF#refs/tags/}"

case "$TAG" in
  contextcore-v*)
    PREFIX="contextcore"
    SOURCE="packages/core"
    PACKAGE="contextunity-core"
    ;;
  contextbrain-v*)
    PREFIX="contextbrain"
    SOURCE="services/brain"
    PACKAGE="contextunity-brain"
    ;;
  contextrouter-v*)
    PREFIX="contextrouter"
    SOURCE="services/router"
    PACKAGE="contextunity-router"
    ;;
  contextworker-v*)
    PREFIX="contextworker"
    SOURCE="services/worker"
    PACKAGE="contextunity-worker"
    ;;
  contextunity-cli-v*)
    PREFIX="contextunity-cli"
    SOURCE="packages/cli"
    PACKAGE="contextunity-cli"
    ;;
  *)
    echo "Unknown release tag: ${TAG}"
    echo "Expected: contextcore-v*, contextbrain-v*, contextrouter-v*, contextworker-v*, contextunity-cli-v*"
    exit 1
    ;;
esac

VERSION="${TAG#${PREFIX}-v}"
PYPROJECT_VERSION="$(grep -m1 '^version = ' "${SOURCE}/pyproject.toml" | sed -E 's/^version = "(.*)"/\1/')"

if [[ "${VERSION}" != "${PYPROJECT_VERSION}" ]]; then
  echo "Tag version (${VERSION}) does not match ${SOURCE}/pyproject.toml (${PYPROJECT_VERSION})"
  exit 1
fi

echo "Release tag ${TAG} matches ${PACKAGE} ${PYPROJECT_VERSION}"
