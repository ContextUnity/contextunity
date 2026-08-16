"""Tests for contextshield create-forge provisioning."""

from __future__ import annotations

import os
from pathlib import Path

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
<<<<<<< HEAD
=======


def test_create_view_delegates_to_create_forge(local_shield_db: Path) -> None:
    result = runner.invoke(app, ["create-view"])
    assert result.exit_code == 0
    assert "deprecated" in result.stdout.lower()
    assert FORGE_PROJECT_ID in result.stdout
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
