"""Cardinality guard for Stage B terminal runtime-evidence finalization (supplemental to ACDD lint)."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

ROUTER_ROOT = Path(__file__).resolve().parents[2]
EXECUTION_PACKAGE = (
    ROUTER_ROOT / "src" / "contextunity" / "router" / "service" / "mixins" / "execution"
)
EXECUTION_HANDLERS = (
    EXECUTION_PACKAGE / "agent.py",
    EXECUTION_PACKAGE / "agent_unary.py",
    EXECUTION_PACKAGE / "node.py",
)


def _dotted_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def _calls(tree: ast.AST) -> Iterator[ast.Call]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield node


def _call_basename(call: ast.Call) -> str | None:
    name = _dotted_name(call.func)
    return name.rsplit(".", 1)[-1] if name else None


def test_secured_handlers_delegate_once_to_shared_finalizer() -> None:
    """Each secured execution handler invokes ``finalize_runtime_evidence`` once cleanly."""
    for path in EXECUTION_HANDLERS:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        direct_trace_calls = [
            call for call in _calls(tree) if _call_basename(call) == "log_execution_trace"
        ]
        finalizer_calls = [
            call for call in _calls(tree) if _call_basename(call) == "finalize_runtime_evidence"
        ]
        assert not direct_trace_calls, (
            f"{path.name} must not finalize through log_execution_trace directly"
        )
        assert len(finalizer_calls) == 1, (
            f"{path.name} must call finalize_runtime_evidence exactly once; "
            f"found lines {[call.lineno for call in finalizer_calls]}"
        )


pytestmark = pytest.mark.ordinary
