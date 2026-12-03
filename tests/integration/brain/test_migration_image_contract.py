"""Build-contract tests for the Compose Brain migration image."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
from pathlib import Path
from typing import TypeGuard
from uuid import uuid4

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_CONFIG_TIMEOUT_SECONDS = 30
_BUILD_TIMEOUT_SECONDS = 600
_EXECUTABLE_TIMEOUT_SECONDS = 60
_MIGRATION_TIMEOUT_SECONDS = 180


def _is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


# Shared Compose secrets have no defaults; tests pass the explicit local-dev profile.
_LOCAL_DEV_COMPOSE = ["docker", "compose", "--env-file", "infrastructure/docker/local-dev.env"]


def _compose_command(project_name: str, *arguments: str) -> list[str]:
    """Build an isolated invocation of the resolved live-runtime topology."""
    return [
        *_LOCAL_DEV_COMPOSE,
        "--project-name",
        project_name,
        "--file",
        "docker-compose.yml",
        "--file",
        "infrastructure/docker/compose.worker-live-runtime.yml",
        *arguments,
    ]


def _available_loopback_port() -> int:
    """Reserve a currently free host port for an isolated disposable Compose service."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    assert isinstance(port, int)
    return port


def _isolated_environment(project_name: str) -> dict[str, str]:
    """Keep the migration-image receipt in the test-only Compose database."""
    return {
        **os.environ,
        "CU_ISOLATED_POSTGRES_USER": "isolated_test",
        "CU_ISOLATED_POSTGRES_PASSWORD": secrets.token_hex(24),
        "CU_ISOLATED_POSTGRES_DATABASE": "isolated_test",
        "CU_ISOLATED_BRAIN_SCHEMA": "isolated_test",
        "CU_COMPOSE_POSTGRES_CONTAINER": f"{project_name}-postgres",
        "POSTGRES_PORT": str(_available_loopback_port()),
    }


@pytest.mark.integration
@pytest.mark.integration_live
def test_brain_migrate_resolved_image_has_alembic() -> None:
    """Resolved Compose config builds an isolated image with Alembic available."""
    resolved = subprocess.run(
        [*_LOCAL_DEV_COMPOSE, "config", "--format", "json"],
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
    assert set(dependencies) == {"postgres"}

    subprocess.run(
        [*_LOCAL_DEV_COMPOSE, "build", "brain-migrate"],
        cwd=_ROOT,
        check=True,
        timeout=_BUILD_TIMEOUT_SECONDS,
    )
    executable = subprocess.run(
        [
            *_LOCAL_DEV_COMPOSE,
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


@pytest.mark.integration
@pytest.mark.integration_live
def test_brain_migrate_service_bootstraps_a_fresh_compose_postgres_catalog() -> None:
    """Run the resolved migration image against a fresh Compose Postgres service."""
    project_name = f"cu-migration-image-{uuid4().hex}"
    environment = _isolated_environment(project_name)
    try:
        subprocess.run(
            _compose_command(project_name, "up", "--build", "--wait", "postgres"),
            cwd=_ROOT,
            env=environment,
            check=True,
            timeout=_BUILD_TIMEOUT_SECONDS,
        )
        migrated = subprocess.run(
            _compose_command(project_name, "run", "--rm", "--no-deps", "brain-migrate"),
            cwd=_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=_MIGRATION_TIMEOUT_SECONDS,
        )
        assert migrated.returncode == 0, migrated.stderr

        catalog = subprocess.run(
            _compose_command(
                project_name,
                "exec",
                "-T",
                "postgres",
                "psql",
                "-U",
                "isolated_test",
                "-d",
                "isolated_test",
                "-At",
                "-c",
                "SELECT version_num FROM public.alembic_version; "
                "SELECT n.nspname || '.' || c.relname FROM pg_class AS c "
                "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
                "WHERE c.oid = 'isolated_test.cells'::regclass;",
            ),
            cwd=_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=True,
            timeout=_EXECUTABLE_TIMEOUT_SECONDS,
        )
        assert catalog.stdout.splitlines() == ["0001_brain_v1_canonical", "isolated_test.cells"]
    finally:
        subprocess.run(
            _compose_command(project_name, "down", "--volumes", "--remove-orphans"),
            cwd=_ROOT,
            env=environment,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_EXECUTABLE_TIMEOUT_SECONDS,
        )
