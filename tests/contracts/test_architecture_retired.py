"""Retired public-surface architecture guards."""

from __future__ import annotations

import re

import pytest

from ._architecture_scan import MONOREPO_ROOT, SERVICES_DIR, all_source_python_files

pytestmark = pytest.mark.contract


def test_local_auth_posture_has_no_service_or_deployment_switch() -> None:
    """Only the local CLI runtime may activate the simplified posture."""
    cli_local_root = "packages/cli/src/contextunity/cli/local/"
    cli_local_commands = {"packages/cli/src/contextunity/cli/commands/local_auth.py"}
    activation_import = "contextunity.cli.local.activation"
    local_mode_writes = (
        re.compile(r"\blocal_mode\s*=\s*True\b"),
        re.compile(r"[\"']local_mode[\"']\s*:\s*True\b"),
    )
    violations: list[str] = []
    for filepath in all_source_python_files():
        relative = filepath.relative_to(MONOREPO_ROOT).as_posix()
        if relative.startswith(cli_local_root) or relative in cli_local_commands:
            continue
        source = filepath.read_text(encoding="utf-8", errors="replace")
        if activation_import in source or any(pattern.search(source) for pattern in local_mode_writes):
            violations.append(relative)
    deployment_files = [MONOREPO_ROOT / "docker-compose.yml"]
    deployment_files.extend(path for path in (MONOREPO_ROOT / "infrastructure").rglob("*") if path.is_file())
    for pattern in ("*.env*", "*.yml", "*.yaml", "*.toml"):
        deployment_files.extend(path for path in SERVICES_DIR.rglob(pattern) if path.is_file())
    for filepath in deployment_files:
        if "CU_LOCAL_MODE" in filepath.read_text(encoding="utf-8", errors="replace"):
            violations.append(filepath.relative_to(MONOREPO_ROOT).as_posix())
    assert not violations, f"Local auth downgrade surface outside CLI ownership: {sorted(set(violations))}"
