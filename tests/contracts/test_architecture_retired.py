"""Retired public-surface and ownership architecture guards."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from ._architecture_scan import (
    MONOREPO_ROOT,
    SERVICES_DIR,
    all_source_python_files,
)

pytestmark = pytest.mark.contract


_FORGE_WORKSPACE_FACADE_NAMES = (
    "service.py",
    "identity.py",
    "ast_search.py",
    "checkpoint_admission.py",
    "checkpoint_service.py",
    "checkpoint_support.py",
    "code_map_service.py",
)


def _call_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return {
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))
    }


def test_forge_workspace_jobs_compose_generic_worker_and_code_map_publisher() -> None:
    """Forge maintenance effects stay behind the generic worker and durable handler."""
    forge_root = SERVICES_DIR / "forge" / "src" / "contextunity" / "forge"
    legacy_root = forge_root / "local_evidence"
    if legacy_root.exists():
        assert not any(legacy_root.rglob("*.py"))
    worker_calls = _call_names(forge_root / "jobs" / "worker.py")
    refresh_calls = _call_names(forge_root / "workspace" / "code_map" / "refresh_job.py")
    publication_calls = _call_names(forge_root / "workspace" / "code_map" / "code_map_publication.py")
    docs_tree = ast.parse((forge_root / "cli" / "docs.py").read_text(encoding="utf-8"))
    docs_calls = {
        node.func.id for node in ast.walk(docs_tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    literals = {
        node.value for node in ast.walk(docs_tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert {"register_code_map_refresh_job", "register_documentation_jobs"} <= worker_calls
    assert "build_validate_and_publish_code_map" in refresh_calls
    assert "build_code_map" in publication_calls and "build" in publication_calls
    assert "ForgeJobRegistry" not in docs_calls
    assert "forge-doc-worker.lock" not in literals


def test_local_auth_posture_has_no_service_or_deployment_switch() -> None:
    """Only ``contextunity.cli.local`` may activate the simplified runtime."""
    cli_local_root = "packages/cli/src/contextunity/cli/local/"
    cli_local_commands = {"packages/cli/src/contextunity/cli/commands/local_auth.py"}
    activation_import = "contextunity.cli.local.activation"
    local_mode_writes = (
        re.compile(r"\blocal_mode\s*=\s*True\b"),
        re.compile(r"[\"']local_mode[\"']\s*:\s*True\b"),
    )
    violations: list[str] = []

    for filepath in all_source_python_files():
        rel_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        if rel_path.startswith(cli_local_root) or rel_path in cli_local_commands:
            continue
        content = filepath.read_text(encoding="utf-8", errors="replace")
        if activation_import in content or any(pattern.search(content) for pattern in local_mode_writes):
            violations.append(rel_path)

    deployment_files = [MONOREPO_ROOT / "docker-compose.yml"]
    deployment_files.extend(path for path in (MONOREPO_ROOT / "infrastructure").rglob("*") if path.is_file())
    for pattern in ("*.env*", "*.yml", "*.yaml", "*.toml"):
        deployment_files.extend(path for path in SERVICES_DIR.rglob(pattern) if path.is_file())
    for filepath in deployment_files:
        if "CU_LOCAL_MODE" in filepath.read_text(encoding="utf-8", errors="replace"):
            violations.append(filepath.relative_to(MONOREPO_ROOT).as_posix())

    assert not violations, f"Local auth downgrade surface outside CLI ownership: {sorted(set(violations))}"
