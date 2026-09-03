"""Regression tests for shared autonomous-service permission profiles."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.cli.validate import main as validate_manifest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import (
    Permissions,
    brain_caller_permissions,
    service_session_permissions,
)

PermissionProfileResolver = Callable[[str], tuple[str, ...]]


def test_manifest_validation_prints_worker_and_shield_session_permissions(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    manifest.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: permission-profile-test
  name: Permission profile test
services:
  worker:
    enabled: true
  shield:
    enabled: true
""",
        encoding="utf-8",
    )

    assert validate_manifest([str(manifest), "--quiet"]) == 0

    assert set(capsys.readouterr().out.strip().split(",")) == {
        Permissions.SHIELD_SESSION_TOKEN_ISSUE,
        Permissions.WORKER_EXECUTE,
        Permissions.WORKER_SCHEDULE,
        Permissions.BRAIN_READ,
        Permissions.BRAIN_WRITE,
        Permissions.BRAIN_EMBED,
        Permissions.DOCS_READ,
        Permissions.MEMORY_READ,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_WRITE,
        Permissions.ROUTER_EXECUTE,
        Permissions.SHIELD_SECRETS_READ,
        Permissions.SHIELD_SECRETS_WRITE,
    }


def test_worker_brain_token_is_bounded_by_worker_session() -> None:
    assert set(brain_caller_permissions("worker")) <= set(
        service_session_permissions("worker"),
    )


def test_forge_brain_token_has_only_document_lifecycle_permissions() -> None:
    assert brain_caller_permissions("forge") == (
        Permissions.BRAIN_READ,
        Permissions.BRAIN_WRITE,
        Permissions.BRAIN_EMBED,
        Permissions.DOCS_READ,
        Permissions.DOCS_WRITE,
    )


def test_forge_documentation_reader_and_writer_profiles_are_separate() -> None:
    assert brain_caller_permissions("forge_docs_reader") == (
        Permissions.BRAIN_READ,
        Permissions.DOCS_READ,
    )
    assert brain_caller_permissions("forge_docs_writer") == brain_caller_permissions("forge")


@pytest.mark.parametrize(
    ("resolver", "subject"),
    [
        (service_session_permissions, "unknown-service"),
        (brain_caller_permissions, "unknown-caller"),
    ],
)
def test_unknown_permission_profile_fails_closed(
    resolver: PermissionProfileResolver,
    subject: str,
) -> None:
    with pytest.raises(ConfigurationError, match="Known values"):
        resolver(subject)
