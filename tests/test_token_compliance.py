"""Static token and interceptor inventory for production gRPC call sites."""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from contextunity.brain.service.interceptors import RPC_PERMISSION_MAP as BRAIN_RPC_MAP
from contextunity.core import brain_pb2_grpc
from contextunity.router.service.interceptors import RPC_PERMISSION_MAP as ROUTER_RPC_MAP
from contextunity.worker.interceptors import RPC_PERMISSION_MAP as WORKER_RPC_MAP

pytestmark = pytest.mark.contract

_ROOT = Path(__file__).resolve().parents[1]
_SRC_ROOTS = (
    _ROOT / "services" / "brain" / "src",
    _ROOT / "extensions" / "commerce" / "src",
    _ROOT / "packages" / "core" / "src",
    _ROOT / "services" / "router" / "src",
    _ROOT / "services" / "shield" / "src",
    _ROOT / "services" / "view" / "src",
    _ROOT / "services" / "worker" / "src",
    _ROOT / "services" / "workshop" / "src",
)
_EXCLUDE = ("__pycache__", ".pyc", "migrations", "_pb2.py", "_pb2_grpc.py")
_BRAIN_TOKEN_ALLOW = (
    "contextunity/core/sdk/brain/__init__.py",
    "contextunity/core/sdk/brain/base.py",
    "contextunity/core/sdk/clients/brain/__init__.py",
    "contextunity/core/sdk/smart_client.py",
    "core/tests.py",
    "brain_token.py",
    "catalogue/signals.py",
)
_WORKER_TOKEN_ALLOW = (
    "contextunity/core/sdk/worker_client.py",
    "contextunity/core/sdk/smart_client.py",
)
_INSECURE_ALLOW = (
    "contextunity/core/grpc_utils.py",
    "contextunity/shield/tls.py",
    "contextunity/core/sdk/brain/base.py",
)
_ROUTER_IDENTITY_ONLY = frozenset({"RegisterManifest", "ToolExecutorStream"})
_ROUTER_EXPECTED = frozenset(
    {
        "ExecuteAgent",
        "StreamAgent",
        "ExecuteDispatcher",
        "StreamDispatcher",
        "RegisterManifest",
        "ToolExecutorStream",
        "ExecuteNode",
    }
)
_WORKER_EXPECTED = frozenset({"StartWorkflow", "GetTaskStatus", "ExecuteCode", "RegisterSchedules"})
_DEPRECATED = ("security_enabled", "EnforcementMode", "SECURITY_ENABLED")
_Scan = Callable[[], list[str]]
_CLIENT_MODULES = {
    "BrainClient": frozenset(
        {
            "contextunity.core",
            "contextunity.core.sdk",
            "contextunity.core.sdk.clients",
            "contextunity.core.sdk.clients.brain",
        }
    ),
    "WorkerClient": frozenset(
        {
            "contextunity.core",
            "contextunity.core.sdk",
            "contextunity.core.sdk.clients",
            "contextunity.core.sdk.clients.worker",
        }
    ),
}


def _src_files() -> Iterator[Path]:
    for root in _SRC_ROOTS:
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            text = str(path)
            if any(part in text for part in _EXCLUDE):
                continue
            yield path


def _allowed(path: Path, allow: tuple[str, ...]) -> bool:
    rel = str(path.relative_to(_ROOT))
    return any(entry in rel for entry in allow)


def _constructor_references(tree: ast.AST, name: str) -> set[tuple[str, ...]]:
    references: set[tuple[str, ...]] = set()
    modules = _CLIENT_MODULES[name]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in modules:
            for imported in node.names:
                if imported.name == name:
                    references.add((imported.asname or imported.name,))
        elif isinstance(node, ast.Import):
            for imported in node.names:
                imported_name = imported.name
                if imported_name in modules:
                    references.add((*((imported.asname or imported_name).split(".")), name))
    return references


def _missing_token_calls(tree: ast.AST, name: str) -> list[tuple[int, str]]:
    references = _constructor_references(tree, name)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        parts = _attribute_parts(node.func)
        if parts not in references:
            continue
        if not any(keyword.arg == "token" for keyword in node.keywords):
            found.append((node.lineno, ast.unparse(node.func)))
    return found


def _assert_constructor_reference_sensitivity(name: str) -> None:
    tree = ast.parse(
        f"""
from unrelated import {name} as Unrelated
from contextunity.core.sdk.clients import {name} as Client
import contextunity.core.sdk.clients as clients
Unrelated()
Client()
clients.{name}()
clients.{name}(token=token)
"""
    )
    assert _missing_token_calls(tree, name) == [(6, "Client"), (7, f"clients.{name}")]


def _constructor_missing_token(name: str, allow: tuple[str, ...]) -> list[str]:
    found: list[str] = []
    for path in _src_files():
        if _allowed(path, allow):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=str(path))
        for line, callee in _missing_token_calls(tree, name):
            found.append(f"{path.relative_to(_ROOT)}:{line}:{callee}")
    return found


def _attribute_parts(node: ast.AST) -> tuple[str, ...]:
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        return (*_attribute_parts(node.value), node.attr)
    return ()


def _brain_client_missing_token() -> list[str]:
    return _constructor_missing_token("BrainClient", _BRAIN_TOKEN_ALLOW)


def _worker_client_missing_token() -> list[str]:
    return _constructor_missing_token("WorkerClient", _WORKER_TOKEN_ALLOW)


def _raw_insecure_channel() -> list[str]:
    pattern = re.compile(r"grpc\.insecure_channel\(")
    found: list[str] = []
    for path in _src_files():
        if _allowed(path, _INSECURE_ALLOW):
            continue
        for line_num, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if pattern.search(stripped):
                found.append(f"{path.relative_to(_ROOT)}:{line_num}:{stripped[:120]}")
    return found


def _deprecated_interceptor_flags() -> list[str]:
    found: list[str] = []
    for service in ("brain", "router", "worker"):
        src = _ROOT / "services" / service / "src"
        if not src.exists():
            continue
        for path in src.rglob("*.py"):
            name = path.name.lower()
            if "interceptor" not in name and path.name not in {"server.py", "service.py"}:
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if any(flag in stripped for flag in _DEPRECATED):
                    found.append(f"{path.relative_to(_ROOT)}:{line_num}:{stripped[:120]}")
    return found


@pytest.mark.parametrize(
    ("label", "constructor", "scan"),
    [
        ("BrainClient token=", "BrainClient", _brain_client_missing_token),
        ("WorkerClient token=", "WorkerClient", _worker_client_missing_token),
        ("grpc.insecure_channel", None, _raw_insecure_channel),
        ("deprecated interceptor flags", None, _deprecated_interceptor_flags),
    ],
)
def test_production_grpc_constructor_inventory_requires_auth_context(
    label: str, constructor: str | None, scan: _Scan
) -> None:
    if constructor is not None:
        _assert_constructor_reference_sensitivity(constructor)
    found = scan()
    assert found == [], f"{label}:\n" + "\n".join(found)


def test_rpc_permission_maps_cover_known_methods() -> None:
    implemented = {
        name
        for name, value in vars(brain_pb2_grpc.BrainServiceServicer).items()
        if not name.startswith("_") and name[0].isupper() and callable(value)
    }
    brain = set(BRAIN_RPC_MAP)
    assert implemented - brain == set()
    assert brain - implemented == set()
    assert _ROUTER_EXPECTED <= set(ROUTER_RPC_MAP)
    assert _WORKER_EXPECTED <= set(WORKER_RPC_MAP)
    for label, rpc_map in (("Brain", BRAIN_RPC_MAP), ("Router", ROUTER_RPC_MAP), ("Worker", WORKER_RPC_MAP)):
        for rpc, perm in rpc_map.items():
            if label == "Router" and rpc in _ROUTER_IDENTITY_ONLY:
                assert perm == ""
            else:
                assert perm
                assert ":" in perm
