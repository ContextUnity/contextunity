"""Isolated Git subprocess execution for tooling-test repositories."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_REPOSITORY_SELECTION_ENVIRONMENT: tuple[str, ...] = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CEILING_DIRECTORIES",
    "GIT_DIR",
    "GIT_DISCOVERY_ACROSS_FILESYSTEM",
    "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_INTERNAL_SUPER_PREFIX",
    "GIT_NAMESPACE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_QUARANTINE_PATH",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
)


def git_repository_environment() -> dict[str, str]:
    """Return an environment without inherited Git repository selection."""
    environment = os.environ.copy()
    for name in _REPOSITORY_SELECTION_ENVIRONMENT:
        environment.pop(name, None)
    return environment


def run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run Git against ``root`` without inherited repository selection."""
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        env=git_repository_environment(),
    )
