"""Contract tests for ContextUnity ACDD workspace, workflows, spec collections, and AGENTS.md coverage."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from contextunity.core.parsing import yaml_load
from contextunity.core.types import is_object_dict

from ._architecture_scan import MONOREPO_ROOT

pytestmark = pytest.mark.contract

_REQUIRED_ORGAN_COLLECTIONS = frozenset({"platform", "router", "brain", "shield", "worker", "forge"})
_REQUIRED_AUX_COLLECTIONS = frozenset({"backlog", "audits", "plans", "memories", "retrospectives", "legacy_milestones"})
_REQUIRED_WORKFLOWS = (
    ".acdd/workflows/default.yaml",
    ".acdd/workflows/audit.yaml",
    ".acdd/workflows/hotfix.yaml",
    ".acdd/workflows/memory_optimize.yaml",
    ".acdd/workflows/debloat.yaml",
    ".acdd/workflows/docs_update.yaml",
)
_REQUIRED_SPEC_SCHEMAS = (
    ".acdd/specs/audit.yaml",
    ".acdd/specs/backlog.yaml",
    ".acdd/specs/retrospective.yaml",
)


def _find_acdd() -> str | None:
    found = shutil.which("acdd")
    if found is not None:
        return found
    local = Path.home() / ".local" / "bin" / "acdd"
    return str(local) if local.is_file() else None


def _clean_acdd_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in {"ACDD_WORKSPACE_ROOT", "ACDD_WORKTREE", "ACDD_RUN"}}


def test_acdd_yaml_registers_domain_spec_collections_and_budgets() -> None:
    """acdd.yaml must register all six domain spec collections, audits, memories, and max_net_loc."""
    with (MONOREPO_ROOT / "acdd.yaml").open(encoding="utf-8") as stream:
        raw = yaml_load(stream)
    assert is_object_dict(raw)
    specs = raw.get("specs")
    assert is_object_dict(specs)

    registered = set(specs.keys())
    assert _REQUIRED_ORGAN_COLLECTIONS <= registered
    assert _REQUIRED_AUX_COLLECTIONS <= registered
    assert "milestones" not in registered

    for organ in _REQUIRED_ORGAN_COLLECTIONS:
        entry = specs[organ]
        assert is_object_dict(entry)
        assert entry.get("path") == f"docs/specs/{organ}"
        assert entry.get("roadmap") is True
        items = entry.get("items")
        assert is_object_dict(items)
        tasks = items.get("tasks")
        assert is_object_dict(tasks)
        fields = tasks.get("fields")
        assert is_object_dict(fields)
        assert "max_net_loc" in fields

    for name, expected_path in (
        ("audits", "docs/specs/audit"),
        ("backlog", "docs/specs/backlog"),
        ("memories", "docs/memories"),
        ("retrospectives", "docs/memories/.retro"),
    ):
        col = specs[name]
        assert is_object_dict(col)
        assert col.get("path") == expected_path


def test_required_acdd_spec_schemas_and_settings_exist() -> None:
    """All referenced external spec schemas and lint settings must exist on disk."""
    for rel in (*_REQUIRED_SPEC_SCHEMAS, ".acdd/lint/settings.yaml", ".acdd/lint/rules.yaml", ".acdd/lint/zones.yaml"):
        assert (MONOREPO_ROOT / rel).is_file(), f"Missing ACDD contract file: {rel}"


def test_every_workspace_package_and_service_has_agents_md() -> None:
    """Every workspace package and service directory must maintain a subtree AGENTS.md."""
    missing: list[str] = []
    for root_name in ("packages", "services"):
        root = MONOREPO_ROOT / root_name
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            if not (child / "pyproject.toml").is_file():
                continue
            if not (child / "AGENTS.md").is_file():
                missing.append(f"{root_name}/{child.name}/AGENTS.md")
    assert missing == [], f"Missing subtree AGENTS.md files: {missing}"


@pytest.mark.parametrize("workflow_rel", _REQUIRED_WORKFLOWS)
def test_acdd_workflow_validates_cleanly(workflow_rel: str) -> None:
    """Every registered workflow YAML under .acdd/workflows/ must pass `acdd validate`."""
    acdd_bin = _find_acdd()
    if acdd_bin is None:
        if os.environ.get("CU_REQUIRE_ACDD") == "1":
            pytest.fail("acdd binary not found while CU_REQUIRE_ACDD=1")
        pytest.skip("acdd binary not installed")

    result = subprocess.run(
        [acdd_bin, "validate", workflow_rel],
        cwd=MONOREPO_ROOT,
        env=_clean_acdd_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"acdd validate {workflow_rel} failed:\n{result.stdout}\n{result.stderr}"
