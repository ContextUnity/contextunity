"""Tests for contextctl CLI — project management commands."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from contextunity.core.types import is_object_dict, is_object_list
from contextunity.shield.cli import app
from contextunity.shield.db import ShieldDB
from typer.testing import CliRunner

runner = CliRunner()


class _RecordingAdminClient:
    def __init__(self, admin_token: str, *, calls: list[dict[str, object]]) -> None:
        self._calls = calls
        calls.append({"admin_token": admin_token})

    def manage_policy(
        self,
        project_id: str,
        action: str,
        permissions: list[str] | None = None,
        *,
        allowed_tenants: list[str] | None = None,
        revocation_id: str | None = None,
        ttl_seconds: int | None = None,
        hmac_secret: str | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        self._calls.append(
            {
                "project_id": project_id,
                "action": action,
                "permissions": permissions,
                "allowed_tenants": allowed_tenants,
                "revocation_id": revocation_id,
                "ttl_seconds": ttl_seconds,
                "hmac_secret": hmac_secret,
            }
        )
        if action == "reset_hmac":
            return {"status": "ok", "new_hmac_secret": hmac_secret or "generated-secret"}
        if action == "revoke_token":
            return {"status": "ok", "revoked": revocation_id}
        if action == "revoke_all":
            return {"status": "ok", "epoch": 1700000000.0}
        return {"status": "ok", "allowed_tenants": allowed_tenants or []}


def _patch_admin_client(monkeypatch: pytest.MonkeyPatch, calls: list[dict[str, object]]) -> None:
    def _factory(admin_token: str) -> _RecordingAdminClient:
        return _RecordingAdminClient(admin_token, calls=calls)

    monkeypatch.setattr("contextunity.shield.admin.AdminClient", _factory)


def test_compose_shield_authority_db_resolves_to_named_volume() -> None:
    """Resolved Compose topology binds Shield's authority DB to a named volume."""
    compose = Path(__file__).resolve().parents[3] / "docker-compose.yml"
    local_dev_profile = compose.parent / "infrastructure/docker/local-dev.env"
    result = subprocess.run(
        ["docker", "compose", "--env-file", str(local_dev_profile), "-f", str(compose), "config", "--format", "json"],
        cwd=compose.parent,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    resolved: object = json.loads(result.stdout)
    assert is_object_dict(resolved)
    services = resolved.get("services")
    assert is_object_dict(services)
    shield = services.get("shield")
    assert is_object_dict(shield)

    environment = shield.get("environment")
    assert is_object_dict(environment)
    assert environment.get("SHIELD_DB_PATH") == "/data/shield/shield.db"
    assert environment.get("SHIELD_MASTER_KEY_FILE") == "/data/shield/master.key"

    mounts = shield.get("volumes")
    assert is_object_list(mounts)
    assert any(
        is_object_dict(mount)
        and mount.get("type") == "volume"
        and mount.get("source") == "shield_data"
        and mount.get("target") == "/data/shield"
        for mount in mounts
    )

    volumes = resolved.get("volumes")
    assert is_object_dict(volumes)
    shield_volume = volumes.get("shield_data")
    assert is_object_dict(shield_volume)


class TestProjectCreate:
    """contextctl project-create command."""

    def test_project_create(self, local_shield_db: Path) -> None:
        result = runner.invoke(app, ["project-create", "test-proj", "--services", "brain"])
        assert result.exit_code == 0
        assert "test-proj" in result.stdout

    def test_project_create_shows_kid(self, local_shield_db: Path) -> None:
        result = runner.invoke(app, ["project-create", "kid-proj", "--services", "brain"])
        assert result.exit_code == 0
        match = re.search(r"Key ID \(kid\):\s+([^\s]+)", result.stdout)
        assert match is not None
        public_key = ShieldDB(
            str(local_shield_db),
            master_key=os.environ["SHIELD_MASTER_KEY"],
        ).get_public_key("kid-proj")
        assert public_key is not None
        assert match.group(1) == public_key[2]


class TestProjectList:
    """contextctl project-list command."""

    def test_project_list_empty(self, local_shield_db: Path) -> None:
        result = runner.invoke(app, ["project-list"])
        assert result.exit_code == 0
        assert "No projects found" in result.stdout or "No projects registered" in result.stdout

    def test_project_list_after_create(self, local_shield_db: Path) -> None:
        runner.invoke(app, ["project-create", "list-test", "--services", "brain"])

        result = runner.invoke(app, ["project-list"])
        assert result.exit_code == 0
        assert "list-test" in result.stdout


class TestProjectRotate:
    """contextctl project-rotate command."""

    def test_project_rotate(self, local_shield_db: Path) -> None:
        runner.invoke(app, ["project-create", "rotate-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-rotate", "rotate-proj"])
        assert result.exit_code == 0
        assert "rotate-proj" in result.stdout

    def test_project_rotate_nonexistent(self, local_shield_db: Path) -> None:
        result = runner.invoke(app, ["project-rotate", "nonexistent"])
        assert result.exit_code != 0


class TestProjectResetHmac:
    """contextctl project-reset-hmac command."""

    def test_local_reset_hmac(self, local_shield_db: Path) -> None:
        runner.invoke(app, ["project-create", "reset-hmac-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-reset-hmac", "reset-hmac-proj"])
        assert result.exit_code == 0
        assert "HMAC secret reset" in result.stdout


class TestProjectPolicy:
    """contextctl project-policy command."""

    def test_project_policy_view(self, local_shield_db: Path) -> None:
        runner.invoke(app, ["project-create", "policy-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-policy", "policy-proj"])
        assert result.exit_code == 0
        assert "policy-proj" in result.stdout

    def test_project_policy_update_ttl(self, local_shield_db: Path) -> None:
        runner.invoke(app, ["project-create", "ttl-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-policy", "ttl-proj", "--ttl", "1800"])
        assert result.exit_code == 0
        assert "1800" in result.stdout

    def test_project_policy_sets_cross_tenant_ceiling(self, local_shield_db: Path) -> None:
        runner.invoke(app, ["project-create", "tenant-policy-proj", "--services", "worker"])

        result = runner.invoke(
            app,
            ["project-policy", "tenant-policy-proj", "--tenants", "_doc,tenant-staging"],
        )

        assert result.exit_code == 0
        assert "_doc" in result.stdout
        assert "tenant-staging" in result.stdout

    def test_remote_project_policy_forwards_tenant_ceiling(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, object]] = []
        _patch_admin_client(monkeypatch, calls)
        result = runner.invoke(
            app,
            [
                "project-policy",
                "tenant-policy-proj",
                "--admin-token",
                "shield-admin:tenant-policy-proj:secret",
                "--tenants",
                "_doc",
            ],
        )

        assert result.exit_code == 0
        assert calls[-1]["action"] == "set_tenants"
        assert calls[-1]["allowed_tenants"] == ["_doc"]

    def test_revoke_token_requires_admin_token(self, local_shield_db: Path) -> None:
        result = runner.invoke(app, ["project-policy", "some-proj", "--revoke-token", "session:some-proj:abc"])
        assert result.exit_code != 0
        assert "admin-token" in result.stdout

    def test_revoke_token_and_revoke_all_are_mutually_exclusive(self) -> None:
        result = runner.invoke(
            app,
            [
                "project-policy",
                "some-proj",
                "--admin-token",
                "shield-admin:some-proj:secret",
                "--revoke-token",
                "session:some-proj:abc",
                "--revoke-all",
            ],
        )
        assert result.exit_code != 0
        assert "not both" in result.stdout

    def test_revoke_token_calls_admin_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, object]] = []
        _patch_admin_client(monkeypatch, calls)

        result = runner.invoke(
            app,
            [
                "project-policy",
                "some-proj",
                "--admin-token",
                "shield-admin:some-proj:secret",
                "--revoke-token",
                "session:some-proj:abc",
            ],
        )
        assert result.exit_code == 0
        assert calls[-1]["action"] == "revoke_token"
        assert calls[-1]["revocation_id"] == "session:some-proj:abc"

    def test_revoke_all_calls_admin_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, object]] = []
        _patch_admin_client(monkeypatch, calls)

        result = runner.invoke(
            app,
            ["project-policy", "some-proj", "--admin-token", "shield-admin:some-proj:secret", "--revoke-all"],
        )
        assert result.exit_code == 0
        assert calls[-1]["action"] == "revoke_all"
