"""Tests for contextshield create-forge provisioning."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from contextunity.core.permissions import Permissions
from contextunity.shield.cli import app
from contextunity.shield.db import ShieldDB
from contextunity.shield.forge_provisioning import FORGE_DEFAULT_PERMISSIONS, FORGE_PROJECT_ID
from typer.testing import CliRunner

runner = CliRunner()


def test_create_forge_registers_project(local_shield_db: Path) -> None:
    result = runner.invoke(app, ["create-forge"])
    assert result.exit_code == 0
    assert FORGE_PROJECT_ID in result.stdout
    assert "CU_PROJECT_SECRET" in result.stdout

    db = ShieldDB(str(local_shield_db), master_key=os.environ["SHIELD_MASTER_KEY"])
    policy = db.get_policy(FORGE_PROJECT_ID)
    assert policy is not None
    assert set(policy.allowed_permissions) == set(FORGE_DEFAULT_PERMISSIONS)
    assert Permissions.TRACE_ARTIFACT_READ in policy.allowed_permissions
    assert Permissions.TRACE_ARTIFACT_LIFECYCLE not in policy.allowed_permissions


@pytest.mark.usefixtures("local_shield_db")
def test_create_forge_uses_supplied_secret_and_reports_duplicate(tmp_path: Path) -> None:
    secret = "Zk3vQ9xLr7TnB2wYc5HdM8sJf4GpA6eU"
    secret_file = tmp_path / "forge-hmac"
    secret_file.write_text(f"{secret}\n", encoding="utf-8")

    created = runner.invoke(app, ["create-forge", "--hmac-secret-file", str(secret_file)])
    assert created.exit_code == 0, created.output
    assert f"HMAC Secret:     {secret} " in created.output

    duplicate = runner.invoke(app, ["create-forge"])
    assert duplicate.exit_code == 1
    assert "❌ Error:" in duplicate.output and "already exists" in duplicate.output
