"""Tests for contextctl CLI — project management commands."""

from contextunity.shield.cli import app
from typer.testing import CliRunner

runner = CliRunner()


class TestProjectCreate:
    """contextctl project-create command."""

    def test_project_create(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        result = runner.invoke(app, ["project-create", "test-proj", "--services", "brain"])
        assert result.exit_code == 0
        assert "test-proj" in result.stdout

    def test_project_create_shows_kid(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        result = runner.invoke(app, ["project-create", "kid-proj", "--services", "brain"])
        assert result.exit_code == 0
        assert "Key ID (kid):" in result.stdout or "kid" in result.stdout.lower()


class TestProjectList:
    """contextctl project-list command."""

    def test_project_list_empty(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        result = runner.invoke(app, ["project-list"])
        assert result.exit_code == 0
        assert "No projects found" in result.stdout or "No projects registered" in result.stdout

    def test_project_list_after_create(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        runner.invoke(app, ["project-create", "list-test", "--services", "brain"])

        result = runner.invoke(app, ["project-list"])
        assert result.exit_code == 0
        assert "list-test" in result.stdout


class TestProjectRotate:
    """contextctl project-rotate command."""

    def test_project_rotate(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        runner.invoke(app, ["project-create", "rotate-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-rotate", "rotate-proj"])
        assert result.exit_code == 0
        assert "rotate-proj" in result.stdout

    def test_project_rotate_nonexistent(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        result = runner.invoke(app, ["project-rotate", "nonexistent"])
        assert result.exit_code != 0


class TestProjectResetHmac:
    """contextctl project-reset-hmac command."""

    def test_local_reset_hmac(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        runner.invoke(app, ["project-create", "reset-hmac-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-reset-hmac", "reset-hmac-proj"])
        assert result.exit_code == 0
        assert "HMAC secret reset" in result.stdout

    def test_remote_reset_hmac_calls_admin_client(self, monkeypatch):
        calls: list[dict] = []

        class _FakeAdminClient:
            def __init__(self, admin_token):
                calls.append({"admin_token": admin_token})

            def manage_policy(
                self, project_id, action, permissions=None, *, revocation_id=None, ttl_seconds=None, hmac_secret=None
            ):
                calls.append({"project_id": project_id, "action": action, "hmac_secret": hmac_secret})
                return {"status": "ok", "new_hmac_secret": hmac_secret or "generated-secret"}

        monkeypatch.setattr("contextunity.shield.admin.AdminClient", _FakeAdminClient)

        result = runner.invoke(
            app,
            ["project-reset-hmac", "some-proj", "--admin-token", "shield-admin:some-proj:secret"],
        )
        assert result.exit_code == 0
        assert calls[-1]["action"] == "reset_hmac"
        assert "generated-secret" in result.stdout


class TestProjectPolicy:
    """contextctl project-policy command."""

    def test_project_policy_view(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        runner.invoke(app, ["project-create", "policy-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-policy", "policy-proj"])
        assert result.exit_code == 0
        assert "policy-proj" in result.stdout

    def test_project_policy_update_ttl(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        runner.invoke(app, ["project-create", "ttl-proj", "--services", "brain"])

        result = runner.invoke(app, ["project-policy", "ttl-proj", "--ttl", "1800"])
        assert result.exit_code == 0
        assert "1800" in result.stdout

    def test_revoke_token_requires_admin_token(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        result = runner.invoke(app, ["project-policy", "some-proj", "--revoke-token", "session:some-proj:abc"])
        assert result.exit_code != 0
        assert "admin-token" in result.stdout

    def test_revoke_token_and_revoke_all_are_mutually_exclusive(self, monkeypatch):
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

    def test_revoke_token_calls_admin_client(self, monkeypatch):
        calls: list[dict] = []

        class _FakeAdminClient:
            def __init__(self, admin_token):
                calls.append({"admin_token": admin_token})

            def manage_policy(self, project_id, action, permissions=None, *, revocation_id=None, ttl_seconds=None):
                calls.append(
                    {
                        "project_id": project_id,
                        "action": action,
                        "revocation_id": revocation_id,
                        "ttl_seconds": ttl_seconds,
                    }
                )
                return {"status": "ok", "revoked": revocation_id}

        monkeypatch.setattr("contextunity.shield.admin.AdminClient", _FakeAdminClient)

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

    def test_revoke_all_calls_admin_client(self, monkeypatch):
        calls: list[dict] = []

        class _FakeAdminClient:
            def __init__(self, admin_token):
                calls.append({"admin_token": admin_token})

            def manage_policy(self, project_id, action, permissions=None, *, revocation_id=None, ttl_seconds=None):
                calls.append({"project_id": project_id, "action": action})
                return {"status": "ok", "epoch": 1700000000.0}

        monkeypatch.setattr("contextunity.shield.admin.AdminClient", _FakeAdminClient)

        result = runner.invoke(
            app,
            ["project-policy", "some-proj", "--admin-token", "shield-admin:some-proj:secret", "--revoke-all"],
        )
        assert result.exit_code == 0
        assert calls[-1]["action"] == "revoke_all"
