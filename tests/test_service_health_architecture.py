"""No-fallback and typed-boundary guards for service health (supplemental to ACDD lint)."""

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


def _names(tree: ast.AST) -> set[str]:
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def test_service_health_structural_dependency_boundaries() -> None:
    """Keep `# type: ignore`, `Any`/`cast` escapes, and legacy discovery names out of health seams."""
    for path in _TYPED_BOUNDARIES:
        tree = ast.parse(path.read_text(), filename=str(path))
        assert not list(ast.walk(tree)) or not tree.type_ignores, path
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                assert all(alias.name not in {"Any", "cast"} for alias in node.names), path
            if isinstance(node, ast.Call):
                assert not (isinstance(node.func, ast.Name) and node.func.id == "cast"), path
                assert not (isinstance(node.func, ast.Attribute) and node.func.attr == "cast"), path

    reader_tree = ast.parse((_HEALTH / "reader.py").read_text(), filename=str(_HEALTH / "reader.py"))
    reader_names = _names(reader_tree)
    assert "discover_services" in reader_names
    assert {"discover_endpoints", "brain_url", "router_url"}.isdisjoint(reader_names)
