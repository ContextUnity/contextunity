"""Build-contract tests for the Compose Brain migration image."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import TypeGuard

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_CONFIG_TIMEOUT_SECONDS = 30
_BUILD_TIMEOUT_SECONDS = 600
_EXECUTABLE_TIMEOUT_SECONDS = 60


def _is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


@pytest.mark.integration
@pytest.mark.integration_live
def test_brain_migrate_resolved_image_has_alembic() -> None:
    """Resolved Compose config builds an isolated image with Alembic available."""
    resolved = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=_CONFIG_TIMEOUT_SECONDS,
    )
    compose: object = json.loads(resolved.stdout)
    assert _is_object_dict(compose)
    services = compose["services"]
    assert _is_object_dict(services)
    migration = services["brain-migrate"]
    assert _is_object_dict(migration)
    build = migration["build"]
    assert _is_object_dict(build)

    assert build["target"] == "brain-migrate"
    assert migration["command"] == ["alembic", "-c", "alembic.ini", "upgrade", "head"]
    dependencies = migration["depends_on"]
    assert _is_object_dict(dependencies)
    assert set(dependencies) == {"postgres", "forge-document-preflight"}

    subprocess.run(
        ["docker", "compose", "build", "brain-migrate"],
        cwd=_ROOT,
        check=True,
        timeout=_BUILD_TIMEOUT_SECONDS,
    )
    executable = subprocess.run(
        [
            "docker",
            "compose",
            "run",
            "--rm",
            "--no-deps",
            "--entrypoint",
            "alembic",
            "brain-migrate",
            "--version",
        ],
        cwd=_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=_EXECUTABLE_TIMEOUT_SECONDS,
    )
    assert executable.stdout.startswith("alembic ")
