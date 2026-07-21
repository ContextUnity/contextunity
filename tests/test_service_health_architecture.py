"""CU-455 no-fallback and concurrent-scope architecture guards."""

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


def test_service_health_boundaries_use_no_cast_any_or_type_suppression() -> None:
    for path in _TYPED_BOUNDARIES:
        source = path.read_text()
        tree = ast.parse(source)
        assert "pyright: ignore" not in source, path
        assert "type: ignore" not in source, path
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                assert all(alias.name not in {"Any", "cast"} for alias in node.names), path
            if isinstance(node, ast.Call):
                assert not (isinstance(node.func, ast.Name) and node.func.id == "cast"), path
                assert not (isinstance(node.func, ast.Attribute) and node.func.attr == "cast"), path


def test_core_service_health_has_no_durable_or_product_authority_imports() -> None:
    forbidden = (
        "sqlalchemy",
        "sqlite",
        "django",
        "opentelemetry",
        "fault_spool",
        "workspace",
        "jobs",
    )
    for path in _HEALTH.glob("*.py"):
        tree = ast.parse(path.read_text())
        imports = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        imports.extend(alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names)
        assert not [name for name in imports if any(term in name for term in forbidden)], path


def test_reader_uses_registry_rows_and_never_configured_endpoint_fallback() -> None:
    source = (_HEALTH / "reader.py").read_text()
    assert "discover_services" in source
    assert "discover_endpoints" not in source
    assert "brain_url" not in source
    assert "router_url" not in source


def test_cu_452_and_completed_forge_contours_do_not_import_projection() -> None:
    untouched_roots = (
        _ROOT / "packages/cli/src/contextunity/cli/tui",
        _ROOT / "services/forge/src/contextunity/forge/workspace",
        _ROOT / "services/forge/src/contextunity/forge/jobs",
    )
    for root in untouched_roots:
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            assert "service_health" not in path.read_text(), path
