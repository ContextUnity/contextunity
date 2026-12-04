"""INV-CLI-ISOLATION: the CLI imports no service package outside the operator-approved exclusions."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml
from contextunity.cli.commands.config import config_init

from ._architecture_scan import MONOREPO_ROOT, PACKAGES_DIR, collect_python_files

pytestmark = pytest.mark.contract

SERVICE_PACKAGES = ("brain", "router", "shield", "worker", "forge")
# Operator decision (blackboard #88): exact paths only, each owned in ARCH-CLI-ISOLATION.
EXCLUDED_PATHS = frozenset(
    {
        "packages/cli/src/contextunity/cli/local/supervisor.py",
        "packages/cli/src/contextunity/cli/local/activation.py",
        "packages/cli/src/contextunity/cli/local/service_process.py",
        "packages/cli/src/contextunity/cli/local/forge_process.py",
        "packages/cli/src/contextunity/cli/commands/router.py",
    }
)


def _is_service_module(module: str) -> bool:
    parts = module.split(".")
    return len(parts) >= 2 and parts[0] == "contextunity" and parts[1] in SERVICE_PACKAGES


def _service_imports(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names if _is_service_module(alias.name))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module and _is_service_module(node.module):
            found.append(node.module)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute | ast.Name)
            and (node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id) == "import_module"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and _is_service_module(node.args[0].value)
        ):
            found.append(node.args[0].value)
    return found


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from contextunity.router.conductor import load_model_catalog", ["contextunity.router.conductor"]),
        ("import contextunity.brain.core.config.main", ["contextunity.brain.core.config.main"]),
        ("importlib.import_module('contextunity.worker.config')", ["contextunity.worker.config"]),
        ("from contextunity.core.introspection import IntrospectionProjectWire", []),
        ("from contextunity.routerx import thing", []),
    ],
)
def test_service_import_detector_matrix(source: str, expected: list[str]) -> None:
    assert _service_imports(ast.parse(source)) == expected


def test_cli_sources_import_no_service_package_outside_exclusions() -> None:
    violations = [
        f"{rel}: {module}"
        for path in collect_python_files(PACKAGES_DIR / "cli" / "src")
        if (rel := path.relative_to(MONOREPO_ROOT).as_posix()) not in EXCLUDED_PATHS
        for module in _service_imports(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert violations == []


def test_config_init_core_port_defaults_match_service_configs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import BrainConfig
    from contextunity.router.core.config.main import RouterConfig
    from contextunity.worker.config import WorkerConfig

    config_dir = tmp_path / "config"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))

    config_init(yes=True)

    written = yaml.safe_load((config_dir / "contextunity.yml").read_text(encoding="utf-8"))
    assert {service: written[service]["port"] for service in ("brain", "router", "worker")} == {
        "brain": BrainConfig().port,
        "router": RouterConfig().port,
        "worker": WorkerConfig().port,
    }


def test_lint_rule_excludes_exactly_the_operator_approved_paths() -> None:
    rules = yaml.safe_load((MONOREPO_ROOT / ".acdd" / "lint" / "rules.yaml").read_text(encoding="utf-8"))["rules"]
    (rule,) = [rule for rule in rules if rule["id"] == "ARCH-CLI-ISOLATION"]
    assert rule["severity"] == "error"
    assert rule["kind"] == "forbid_dependency"
    assert rule["from"]["zones"] == ["cli"]
    assert set(rule["to"]["zones"]) == set(SERVICE_PACKAGES)
    assert len(rule["from"]["exclude_paths"]) == len(EXCLUDED_PATHS)
    assert frozenset(rule["from"]["exclude_paths"]) == EXCLUDED_PATHS
    assert "R-104 / ADR-0023" in rule["message"]
    assert "local mode redesign milestone" in rule["message"]
