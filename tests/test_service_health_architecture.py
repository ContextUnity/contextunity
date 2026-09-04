"""No-fallback and concurrent-scope architecture guards."""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_HEALTH = _ROOT / "packages/core/src/contextunity/core/service_health"
_TYPED_BOUNDARIES = (
    _ROOT / "packages/core/src/contextunity/core/discovery/async_client.py",
    _ROOT / "packages/core/src/contextunity/core/discovery/services.py",
    _ROOT / "packages/core/src/contextunity/core/grpc_utils.py",
    *tuple(_HEALTH.glob("*.py")),
    _ROOT / "services/router/src/contextunity/router/service_health.py",
    _ROOT / "services/worker/src/contextunity/worker/jobs/memory_synthesis_preflight.py",
)
_FORBIDDEN_IMPORTS = (
    "sqlalchemy",
    "sqlite",
    "django",
    "opentelemetry",
    "fault_spool",
    "workspace",
    "jobs",
)
_UNTOUCHED_ROOTS = (
    _ROOT / "packages/cli/src/contextunity/cli/tui",
    _ROOT / "services/forge/src/contextunity/forge/workspace",
    _ROOT / "services/forge/src/contextunity/forge/jobs",
)
_PROJECTION_CONSUMERS = {
    _ROOT / "packages/cli/src/contextunity/cli/tui/app.py",
}


def _imports(tree: ast.AST) -> set[str]:
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    return imported


def _names(tree: ast.AST) -> set[str]:
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def test_service_health_structural_dependency_boundaries() -> None:
    for path in _TYPED_BOUNDARIES:
        tree = ast.parse(path.read_text(), filename=str(path))
        assert not list(ast.walk(tree)) or not tree.type_ignores, path
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                assert all(alias.name not in {"Any", "cast"} for alias in node.names), path
            if isinstance(node, ast.Call):
                assert not (isinstance(node.func, ast.Name) and node.func.id == "cast"), path
                assert not (isinstance(node.func, ast.Attribute) and node.func.attr == "cast"), path

    for path in _HEALTH.glob("*.py"):
        tree = ast.parse(path.read_text(), filename=str(path))
        imports = _imports(tree)
        assert not [name for name in imports if any(term in name for term in _FORBIDDEN_IMPORTS)], path

    reader_tree = ast.parse((_HEALTH / "reader.py").read_text(), filename=str(_HEALTH / "reader.py"))
    reader_names = _names(reader_tree)
    assert "discover_services" in reader_names
    assert {"discover_endpoints", "brain_url", "router_url"}.isdisjoint(reader_names)

    for root in _UNTOUCHED_ROOTS:
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            if path in _PROJECTION_CONSUMERS:
                continue
            assert not any(
                name.startswith("contextunity.core.service_health")
                for name in _imports(ast.parse(path.read_text(), filename=str(path)))
            ), path
