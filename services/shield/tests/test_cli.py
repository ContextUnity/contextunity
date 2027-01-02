"""Tests for contextctl CLI — project management commands."""

from __future__ import annotations

import io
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

_ADMIN_TOKEN = "shield-admin:some-proj:fixture-admin-credential"
_STRONG_HMAC_SECRET = "Zk3vQ9xLr7TnB2wYc5HdM8sJf4GpA6eU"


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


def _stored_hmac(db_path: Path, project_id: str) -> str | None:
    db = ShieldDB(str(db_path), master_key=os.environ["SHIELD_MASTER_KEY"])
    blobs = db.fetch_project_key_blobs(project_id)
    return db.decrypt_hmac_secret_text(blobs[1]) if blobs is not None else None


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

    @pytest.mark.parametrize("source", ["file", "stdin"])
    @pytest.mark.parametrize(
        ("terminator", "accepted"),
        [(b"", True), (b"\n", True), (b"\r\n", True), (b"\r", False)],
        ids=["bare", "lf", "crlf", "lone-cr"],
    )
    def test_supplied_hmac_secret_is_stored_exactly_or_rejected(
        self,
        local_shield_db: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        source: str,
        terminator: bytes,
        accepted: bool,
    ) -> None:
        ShieldDB(str(local_shield_db), master_key=os.environ["SHIELD_MASTER_KEY"]).create_project(
            "reset-proj", hmac_secret="original"
        )
        secret_file = tmp_path / "hmac-secret"
        for args, secret, unchanged in (
            (["project-create", "new-proj", "--services", "brain"], f"  {_STRONG_HMAC_SECRET} ", None),
            (["project-reset-hmac", "reset-proj"], f" {_STRONG_HMAC_SECRET}-reset  ", "original"),
        ):
            supplied = secret.encode() + terminator
            secret_file.write_bytes(supplied)
            # POSIX stdin keeps CR; CliRunner's stdin would translate it and hide a framing difference.
            monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(supplied), encoding="utf-8", newline="\n"))
            with pytest.raises(SystemExit) as exited:
                app([*args, "--hmac-secret-file", str(secret_file) if source == "file" else "-"])

            output = capsys.readouterr()
            assert exited.value.code == (0 if accepted else 1), output
            assert _stored_hmac(local_shield_db, args[1]) == (secret if accepted else unchanged)
            if not accepted:
                assert "single line of printable ASCII" in output.out
                assert _STRONG_HMAC_SECRET not in output.out + output.err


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


class TestCredentialInput:
    """Admin credentials enter by file or stdin and fail closed before any DB or RPC access."""

    @pytest.fixture(autouse=True)
    def forbid_side_effects(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _unexpected(*_args: object, **_kwargs: object) -> None:
            pytest.fail("credential rejection must precede DB and RPC access")

        monkeypatch.setattr("contextunity.shield.cli._get_shield_db", _unexpected)
        monkeypatch.setattr("contextunity.shield.admin.AdminClient", _unexpected)

    @pytest.mark.parametrize(
        ("command", "option"),
        [
            (["project-create", "p", "--services", "brain"], "--hmac-secret"),
            (["project-reset-hmac", "p"], "--hmac-secret"),
            (["project-reset-hmac", "p"], "--admin-token"),
            (["project-policy", "p"], "--admin-token"),
            (["create-forge"], "--hmac-secret"),
        ],
    )
    def test_argv_credentials_are_rejected_without_echo(self, command: list[str], option: str) -> None:
        for argv in ([option, _STRONG_HMAC_SECRET], [f"{option}={_STRONG_HMAC_SECRET}"]):
            result = runner.invoke(app, [*command, *argv])
            assert result.exit_code == 2
            assert _STRONG_HMAC_SECRET not in result.output

        mistaken_path = runner.invoke(app, [*command, f"{option}-file", _STRONG_HMAC_SECRET])
        assert mistaken_path.exit_code == 1
        assert "existing regular file" in mistaken_path.output
        assert _STRONG_HMAC_SECRET not in mistaken_path.output

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"", "input is empty"),
            (b" \n\t ", "input is empty"),
            (b"\xff\xfe", "could not be read"),
            (b"fixture-first-line\nfixture-second-line", "single line of printable ASCII"),
            (b"fixture-blank-line\n\n", "single line of printable ASCII"),
            (b"fixture\ttab", "single line of printable ASCII"),
            (b"fixture-lone-cr\r", "single line of printable ASCII"),
            (b"fixture-cr-crlf\r\r\n", "single line of printable ASCII"),
            (b"fixture-double-crlf\r\n\r\n", "single line of printable ASCII"),
            (b"fixture-lf-crlf\n\r\n", "single line of printable ASCII"),
            ("fixture-tok\u00e9n".encode(), "single line of printable ASCII"),
        ],
    )
    def test_unusable_credential_content_is_rejected(self, tmp_path: Path, content: bytes, message: str) -> None:
        file = tmp_path / "credential"
        file.write_bytes(content)
        for source in (str(file), "-"):
            result = runner.invoke(app, ["project-policy", "p", "--admin-token-file", source], input=content)
            assert result.exit_code == 1
            assert message in result.output
            assert "fixture" not in result.output

    def test_unusable_credential_files_are_rejected(self, tmp_path: Path) -> None:
        os.mkfifo(fifo := tmp_path / "fifo")
        for location in (fifo, tmp_path, tmp_path / "missing", "x" * 5000, ""):
            result = runner.invoke(app, ["project-policy", "p", "--admin-token-file", str(location)])
            assert result.exit_code == 1
            assert "❌ Error: --admin-token-file" in result.output

    @pytest.mark.parametrize(
        ("command", "message"),
        [
            (["project-reset-hmac", "p", "--hmac-secret-file", "-", "--admin-token-file", "-"], "only one of"),
            (["project-create", "p", "--hmac-secret-file", "-"], "needs --services"),
            (["project-create", "p", "--services", "brain", "--hmac-secret-file", "-"], "at least 32 characters"),
            (["project-reset-hmac", "p", "--hmac-secret-file", "-"], "at least 32 characters"),
            (["create-forge", "--hmac-secret-file", "-"], "at least 32 characters"),
        ],
    )
    def test_ambiguous_stdin_and_weak_hmac_secret_are_rejected(self, command: list[str], message: str) -> None:
        result = runner.invoke(app, command, input="weak-value")
        assert result.exit_code == 1
        assert message in result.output
        assert "weak-value" not in result.output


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

    def test_remote_project_policy_forwards_tenant_ceiling(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        calls: list[dict[str, object]] = []
        _patch_admin_client(monkeypatch, calls)
        token_file = tmp_path / "admin-token"
        token_file.write_text(f" {_ADMIN_TOKEN} \n", encoding="utf-8")
        result = runner.invoke(
            app,
            [
                "project-policy",
                "tenant-policy-proj",
                "--admin-token-file",
                str(token_file),
                "--tenants",
                "_doc",
            ],
        )

        assert result.exit_code == 0
        assert calls[-1]["action"] == "set_tenants"
        assert calls[-1]["allowed_tenants"] == ["_doc"]
        assert calls[0] == {"admin_token": f" {_ADMIN_TOKEN} "}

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
                "--admin-token-file",
                "-",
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
                "--admin-token-file",
                "-",
                "--revoke-token",
                "session:some-proj:abc",
            ],
            input=_ADMIN_TOKEN,
        )
        assert result.exit_code == 0
        assert calls[-1]["action"] == "revoke_token"
        assert calls[-1]["revocation_id"] == "session:some-proj:abc"

    def test_revoke_all_calls_admin_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[dict[str, object]] = []
        _patch_admin_client(monkeypatch, calls)

        result = runner.invoke(
            app,
            ["project-policy", "some-proj", "--admin-token-file", "-", "--revoke-all"],
            input=_ADMIN_TOKEN,
        )
        assert result.exit_code == 0
        assert calls[0] == {"admin_token": _ADMIN_TOKEN}
        assert calls[-1]["action"] == "revoke_all"
