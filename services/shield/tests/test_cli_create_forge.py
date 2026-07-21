"""Tests for contextshield create-forge provisioning."""

from __future__ import annotations

from contextunity.core.permissions import Permissions
from contextunity.shield.cli import app
from contextunity.shield.db import ShieldDB
from contextunity.shield.forge_provisioning import FORGE_DEFAULT_PERMISSIONS, FORGE_PROJECT_ID
from typer.testing import CliRunner

runner = CliRunner()


def test_create_forge_registers_project(tmp_path, monkeypatch):
    db_path = str(tmp_path / "shield.db")
    monkeypatch.setenv("SHIELD_DB_PATH", db_path)
    monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

    result = runner.invoke(app, ["create-forge"])
    assert result.exit_code == 0
    assert FORGE_PROJECT_ID in result.stdout
    assert "CU_PROJECT_SECRET" in result.stdout

    import os

    db = ShieldDB(db_path, master_key=os.environ["SHIELD_MASTER_KEY"])
    policy = db.get_policy(FORGE_PROJECT_ID)
    assert policy is not None
    assert set(policy.allowed_permissions) == set(FORGE_DEFAULT_PERMISSIONS)
    assert Permissions.TRACE_ARTIFACT_READ in policy.allowed_permissions
    assert Permissions.TRACE_ARTIFACT_LIFECYCLE not in policy.allowed_permissions


def test_create_view_delegates_to_create_forge(tmp_path, monkeypatch):
    db_path = str(tmp_path / "forge-alias.db")
    monkeypatch.setenv("SHIELD_DB_PATH", db_path)
    monkeypatch.setenv("SHIELD_MASTER_KEY", "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY=")

    result = runner.invoke(app, ["create-view"])
    assert result.exit_code == 0
    assert "deprecated" in result.stdout.lower()
    assert FORGE_PROJECT_ID in result.stdout
