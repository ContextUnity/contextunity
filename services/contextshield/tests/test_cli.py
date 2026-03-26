"""Tests for contextctl CLI — project management commands."""

import pytest
from contextshield.cli import main


class TestProjectCreate:
    """contextctl project-create command."""

    def test_project_create(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")
        monkeypatch.setattr("builtins.input", lambda _: "y")

        main(["project-create", "test-proj"])
        captured = capsys.readouterr()
        assert "test-proj" in captured.out

    def test_project_create_shows_kid(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")
        monkeypatch.setattr("builtins.input", lambda _: "y")

        main(["project-create", "kid-proj"])
        captured = capsys.readouterr()
        assert "Key ID" in captured.out or "kid" in captured.out.lower()


class TestProjectList:
    """contextctl project-list command."""

    def test_project_list_empty(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        main(["project-list"])
        captured = capsys.readouterr()
        assert "No projects" in captured.out

    def test_project_list_after_create(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")
        monkeypatch.setattr("builtins.input", lambda _: "y")

        main(["project-create", "list-test"])
        capsys.readouterr()  # drain create output

        main(["project-list"])
        captured = capsys.readouterr()
        assert "list-test" in captured.out


class TestProjectRotate:
    """contextctl project-rotate command."""

    def test_project_rotate(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")
        monkeypatch.setattr("builtins.input", lambda _: "y")

        main(["project-create", "rotate-proj"])
        capsys.readouterr()

        main(["project-rotate", "rotate-proj"])
        captured = capsys.readouterr()
        assert "rotate-proj" in captured.out

    def test_project_rotate_nonexistent(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

        with pytest.raises(SystemExit):
            main(["project-rotate", "nonexistent"])


class TestProjectPolicy:
    """contextctl project-policy command."""

    def test_project_policy_view(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")
        monkeypatch.setattr("builtins.input", lambda _: "y")

        main(["project-create", "policy-proj"])
        capsys.readouterr()

        main(["project-policy", "policy-proj"])
        captured = capsys.readouterr()
        assert "policy-proj" in captured.out

    def test_project_policy_update_ttl(self, tmp_path, capsys, monkeypatch):
        db_path = str(tmp_path / "shield.db")
        monkeypatch.setenv("SHIELD_DB_PATH", db_path)
        monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")
        monkeypatch.setattr("builtins.input", lambda _: "y")

        main(["project-create", "ttl-proj"])
        capsys.readouterr()

        main(["project-policy", "ttl-proj", "--ttl", "1800"])
        captured = capsys.readouterr()
        assert "1800" in captured.out
