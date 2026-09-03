"""Tests for Router → Brain service token tenant scoping."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from contextunity.core.exceptions import SecurityError

from contextunity.router.core.brain_token import get_brain_service_token


class TestGetBrainServiceToken:
    def test_empty_allowed_tenants_raises_security_error(self):
        with pytest.raises(SecurityError, match="explicit allowed_tenants"):
            get_brain_service_token(allowed_tenants=())

    def test_whitespace_only_tenants_raises_security_error(self):
        with pytest.raises(SecurityError, match="explicit allowed_tenants"):
            get_brain_service_token(allowed_tenants=("  ", ""))

    def test_normalizes_generator_tenant_scope_and_isolates_cache(self):
        tenant_scope = (tenant for tenant in (" tenant-b ", "tenant-a", "tenant-b", ""))
        token = get_brain_service_token(allowed_tenants=tenant_scope)

        assert token.allowed_tenants == ("tenant-b", "tenant-a")
        assert token.has_permission("brain:read")

        other_scope_token = get_brain_service_token(allowed_tenants=("tenant-c",))
        assert other_scope_token is not token
        assert other_scope_token.allowed_tenants == ("tenant-c",)

    def test_all_router_token_calls_pass_allowed_tenants(self):
        router_src = Path(__file__).resolve().parents[2] / "src" / "contextunity" / "router"
        offenders: list[str] = []
        for path in router_src.rglob("*.py"):
            if path.name == "brain_token.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            direct_names, module_names, import_offenders = _brain_token_import_names(
                tree,
                "contextunity.router."
                + ".".join(path.relative_to(router_src).with_suffix("").parts),
            )
            offenders.extend(
                f"{path.relative_to(router_src)}:{line_no}" for line_no in import_offenders
            )
            for call in ast.walk(tree):
                if (
                    isinstance(call, ast.Call)
                    and _is_brain_token_call(call, direct_names, module_names)
                    and not _has_allowed_tenants(call)
                ):
                    offenders.append(f"{path.relative_to(router_src)}:{call.lineno}")

        direct_names, _, import_offenders = _brain_token_import_names(
            ast.parse("from .brain_token import get_brain_service_token as scoped_token"),
            "contextunity.router.core.memory",
        )
        assert direct_names == {"scoped_token"}
        assert import_offenders == []

        for qualified_alias_source in (
            "import contextunity.router.core.brain_token as bt\n"
            'bt.get_brain_service_token(\nallowed_tenants=("tenant",),\n)\n'
            "bt.get_brain_service_token(\n)\n",
            "from contextunity.router.core import brain_token as bt\n"
            'bt.get_brain_service_token(\nallowed_tenants=("tenant",),\n)\n'
            "bt.get_brain_service_token(\n)\n",
            "import contextunity.router.core.brain_token\n"
            'contextunity.router.core.brain_token.get_brain_service_token(\nallowed_tenants=("tenant",),\n)\n'
            "contextunity.router.core.brain_token.get_brain_service_token(\n)\n",
        ):
            qualified_alias_tree = ast.parse(qualified_alias_source)
            _, module_names, import_offenders = _brain_token_import_names(
                qualified_alias_tree, "contextunity.router.core.memory"
            )
            qualified_calls = [
                node
                for node in ast.walk(qualified_alias_tree)
                if isinstance(node, ast.Call) and _is_brain_token_call(node, set(), module_names)
            ]
            assert [_has_allowed_tenants(call) for call in qualified_calls] == [True, False]
            assert import_offenders == []
        assert offenders == [], "Missing allowed_tenants= at: " + ", ".join(offenders)


def _brain_token_import_names(
    tree: ast.AST, module_name: str
) -> tuple[set[str], set[str], list[int]]:
    """Resolve token imports and reject unexpected relative factories.

    Relative imports resolve against the importing Router module.
    """
    direct_names: set[str] = set()
    module_names: set[str] = set()
    import_offenders: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported_module = node.module
            if node.level:
                package_parts = module_name.split(".")[: -node.level]
                module_parts = node.module.split(".") if node.module else ()
                imported_module = ".".join((*package_parts, *module_parts))
            if imported_module == "contextunity.router.core.brain_token":
                for imported_name in node.names:
                    if imported_name.name == "get_brain_service_token":
                        direct_names.add(imported_name.asname or imported_name.name)
            elif imported_module == "contextunity.router.core":
                for imported_name in node.names:
                    if imported_name.name == "brain_token":
                        module_names.add(imported_name.asname or imported_name.name)
            elif node.level and any(
                imported_name.name == "get_brain_service_token" for imported_name in node.names
            ):
                import_offenders.append(node.lineno)
        elif isinstance(node, ast.Import):
            for imported_name in node.names:
                if imported_name.name == "contextunity.router.core.brain_token":
                    module_names.add(imported_name.asname or imported_name.name)
    return direct_names, module_names, import_offenders


def _is_brain_token_call(call: ast.Call, direct_names: set[str], module_names: set[str]) -> bool:
    if isinstance(call.func, ast.Name):
        return call.func.id in direct_names
    return (
        isinstance(call.func, ast.Attribute)
        and call.func.attr == "get_brain_service_token"
        and _attribute_name(call.func.value) in module_names
    )


def _has_allowed_tenants(call: ast.Call) -> bool:
    return any(keyword.arg == "allowed_tenants" for keyword in call.keywords)


def _attribute_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _attribute_name(node.value)
        if prefix is not None:
            return f"{prefix}.{node.attr}"
    return None


pytestmark = pytest.mark.ordinary
