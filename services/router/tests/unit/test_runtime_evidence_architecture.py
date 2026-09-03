"""AST guards for the Stage B runtime-evidence authority graph.

These tests intentionally describe the cut-over shape, not the gate-off call
graph.  They prevent a second recorder, finalizer, or Brain trace transport
from being introduced while the migration gate exists.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

ROUTER_ROOT = Path(__file__).resolve().parents[2]
ROUTER_PACKAGE = ROUTER_ROOT / "src" / "contextunity" / "router"
EXECUTION_PACKAGE = ROUTER_PACKAGE / "service" / "mixins" / "execution"

RUNTIME_SETUP = EXECUTION_PACKAGE / "runtime_evidence_setup.py"
RUNTIME_FINALIZER = EXECUTION_PACKAGE / "runtime_evidence_finalizer.py"

EXECUTION_HANDLERS = (
    EXECUTION_PACKAGE / "agent.py",
    EXECUTION_PACKAGE / "agent_unary.py",
    EXECUTION_PACKAGE / "node.py",
)
GATE_OFF_TRACE_OWNERS = (
    ROUTER_PACKAGE / "cortex" / "dispatcher_agent" / "nodes" / "trace.py",
    ROUTER_PACKAGE / "cortex" / "compiler" / "platform_tools" / "reflect.py",
)


def _router_trees() -> Iterator[tuple[Path, ast.Module]]:
    for path in sorted(ROUTER_PACKAGE.rglob("*.py")):
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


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


def _locations(items: list[tuple[Path, ast.Call]]) -> list[str]:
    return [f"{path.relative_to(ROUTER_ROOT).as_posix()}:{call.lineno}" for path, call in items]


def _module_name(path: Path) -> str:
    relative = path.relative_to(ROUTER_PACKAGE).with_suffix("")
    return ".".join(("contextunity", "router", *relative.parts))


def _resolve_from_module(module_name: str, node: ast.ImportFrom) -> str | None:
    if node.module is None:
        return None
    if node.level == 0:
        return node.module
    package = module_name.split(".")[:-1]
    parent_count = node.level - 1
    if parent_count > len(package):
        return None
    return ".".join((*package[: len(package) - parent_count], node.module))


def _reference_bindings(
    path: Path,
    tree: ast.Module,
    *,
    expected_module: str,
    expected_symbol: str,
) -> tuple[set[str], set[str], set[str]]:
    symbols: set[str] = set()
    modules: set[str] = set()
    unknown: set[str] = set()
    module_name = _module_name(path)
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            imported_module = _resolve_from_module(module_name, node)
            for alias in node.names:
                binding = alias.asname or alias.name
                if imported_module == expected_module and alias.name == expected_symbol:
                    symbols.add(binding)
                elif f"{imported_module}.{alias.name}" == expected_module:
                    modules.add(binding)
                elif alias.name == expected_symbol and alias.asname is not None:
                    unknown.add(binding)
                elif alias.name == expected_module.rsplit(".", 1)[-1] and alias.asname is not None:
                    unknown.add(binding)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                binding = alias.asname or alias.name
                if alias.name == expected_module:
                    modules.add(binding)
                elif (
                    alias.asname is not None
                    and alias.name.rsplit(".", 1)[-1] == expected_module.rsplit(".", 1)[-1]
                ):
                    unknown.add(binding)
    return symbols, modules, unknown


def _is_resolved_reference(
    path: Path,
    tree: ast.Module,
    call: ast.Call,
    *,
    expected_module: str,
    expected_symbol: str,
) -> tuple[bool, bool]:
    symbols, modules, unknown = _reference_bindings(
        path,
        tree,
        expected_module=expected_module,
        expected_symbol=expected_symbol,
    )
    name = _dotted_name(call.func)
    if name in symbols or any(name == f"{module}.{expected_symbol}" for module in modules):
        return True, False
    if name in unknown or any(name == f"{module}.{expected_symbol}" for module in unknown):
        return False, True
    return False, _call_basename(call) == expected_symbol


def _is_recorder_none_guard(test: ast.expr) -> bool:
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or len(test.comparators) != 1:
        return False
    if not isinstance(test.ops[0], (ast.Is, ast.Eq)):
        return False
    left, right = test.left, test.comparators[0]
    if isinstance(left, ast.Constant) and left.value is None:
        candidate = right
    elif isinstance(right, ast.Constant) and right.value is None:
        candidate = left
    else:
        return False
    name = _dotted_name(candidate) or ""
    if isinstance(candidate, ast.Call):
        name = _dotted_name(candidate.func) or ""
    return "recorder" in name.lower()


def _is_recorder_active_guard(test: ast.expr) -> bool:
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or len(test.comparators) != 1:
        return False
    if not isinstance(test.ops[0], (ast.IsNot, ast.NotEq)):
        return False
    left, right = test.left, test.comparators[0]
    if isinstance(left, ast.Constant) and left.value is None:
        candidate = right
    elif isinstance(right, ast.Constant) and right.value is None:
        candidate = left
    else:
        return False
    name = _dotted_name(candidate) or ""
    if isinstance(candidate, ast.Call):
        name = _dotted_name(candidate.func) or ""
    return "recorder" in name.lower()


class _GatedTraceWriterVisitor:
    def __init__(self, matcher: Callable[[ast.Call], bool]) -> None:
        self.matcher = matcher
        self.none_guard_depth = 0
        self.unguarded: list[ast.Call] = []

    def visit(self, node: ast.AST) -> None:
        if isinstance(node, ast.If):
            self.visit_if(node)
        elif isinstance(node, ast.AsyncFunctionDef):
            self.visit_async_function(node)
        elif isinstance(node, ast.Call):
            self.visit_call(node)
        else:
            for child in ast.iter_child_nodes(node):
                self.visit(child)

    def visit_if(self, node: ast.If) -> None:
        guarded = _is_recorder_none_guard(node.test)
        if guarded:
            self.none_guard_depth += 1
        for child in node.body:
            self.visit(child)
        if guarded:
            self.none_guard_depth -= 1
        for child in node.orelse:
            self.visit(child)

    def visit_async_function(self, node: ast.AsyncFunctionDef) -> None:
        active_guard_seen = False
        for child in node.body:
            if active_guard_seen:
                self.none_guard_depth += 1
                self.visit(child)
                self.none_guard_depth -= 1
            else:
                self.visit(child)
            if (
                isinstance(child, ast.If)
                and _is_recorder_active_guard(child.test)
                and any(isinstance(item, ast.Return) for item in child.body)
            ):
                active_guard_seen = True

    def visit_call(self, node: ast.Call) -> None:
        if self.matcher(node) and self.none_guard_depth == 0:
            self.unguarded.append(node)
        for child in ast.iter_child_nodes(node):
            self.visit(child)


def _is_gate_off_trace_call(call: ast.Call) -> bool:
    if _call_basename(call) in {"log_execution_trace", "log_trace"}:
        return True
    if _call_basename(call) != "get_tool" or not call.args:
        return False
    first = call.args[0]
    return isinstance(first, ast.Constant) and first.value == "log_execution_trace"


def _unguarded_gate_off_trace_lines(source: str) -> list[int]:
    visitor = _GatedTraceWriterVisitor(_is_gate_off_trace_call)
    visitor.visit(ast.parse(source))
    return [call.lineno for call in visitor.unguarded]


def _assert_runtime_evidence_authority_topology(trees: dict[Path, ast.Module]) -> None:
    recorder_module = "contextunity.router.modules.observability.runtime_run_recorder"
    finalizer_module = "contextunity.router.service.mixins.execution.trace_persistence"
    constructions: list[tuple[Path, ast.Call]] = []
    finalizer_calls: list[tuple[Path, ast.Call]] = []
    unrecognized_recorder_calls: list[tuple[Path, ast.Call]] = []
    unrecognized_finalizer_calls: list[tuple[Path, ast.Call]] = []
    legacy_brain_trace_calls: list[tuple[Path, ast.Call]] = []
    gate_off_trace_calls: list[tuple[Path, ast.Call]] = []
    for path, tree in trees.items():
        for call in _calls(tree):
            is_recorder, unknown_recorder = _is_resolved_reference(
                path,
                tree,
                call,
                expected_module=recorder_module,
                expected_symbol="RuntimeRunRecorder",
            )
            if is_recorder:
                constructions.append((path, call))
            if unknown_recorder:
                unrecognized_recorder_calls.append((path, call))

            is_finalizer, unknown_finalizer = _is_resolved_reference(
                path,
                tree,
                call,
                expected_module=finalizer_module,
                expected_symbol="finalize_terminal_trace",
            )
            if is_finalizer:
                finalizer_calls.append((path, call))
            if unknown_finalizer:
                unrecognized_finalizer_calls.append((path, call))

            if _call_basename(call) == "log_execution_trace":
                legacy_brain_trace_calls.append((path, call))
            if path in GATE_OFF_TRACE_OWNERS and _is_gate_off_trace_call(call):
                gate_off_trace_calls.append((path, call))

    assert not unrecognized_recorder_calls, (
        "RuntimeRunRecorder construction must use a resolved direct or module import; "
        f"unrecognized forms: {_locations(unrecognized_recorder_calls)}"
    )
    assert not unrecognized_finalizer_calls, (
        "finalize_terminal_trace calls must use a resolved direct or module import; "
        f"unrecognized forms: {_locations(unrecognized_finalizer_calls)}"
    )
    assert len(constructions) == 1, (
        "RuntimeRunRecorder must be constructed exactly once by the central "
        f"runtime setup; found {_locations(constructions)}"
    )
    assert constructions[0][0] == RUNTIME_SETUP
    assert len(finalizer_calls) == 1, (
        "Only runtime_evidence_finalizer may call trace_persistence.finalize_terminal_trace; "
        f"found {_locations(finalizer_calls)}"
    )
    assert finalizer_calls[0][0] == RUNTIME_FINALIZER
    assert not legacy_brain_trace_calls, (
        "Router production source must not call the legacy Brain trace transport; "
        f"found {_locations(legacy_brain_trace_calls)}"
    )
    assert not gate_off_trace_calls, (
        "Gate-off trace owners must not invoke a dynamic terminal trace writer; "
        f"found {_locations(gate_off_trace_calls)}"
    )


def test_gated_writer_visitor_is_non_vacuous() -> None:
    cases: tuple[tuple[str, list[int]], ...] = (
        ("async def f():\n    get_tool('log_execution_trace')\n", [2]),
        (
            "async def f():\n"
            "    if get_active_run_recorder() is None:\n"
            "        get_tool('log_execution_trace')\n",
            [],
        ),
        (
            "async def f():\n"
            "    if get_active_run_recorder() is not None:\n"
            "        return {}\n"
            "    get_tool('log_execution_trace')\n",
            [],
        ),
        (
            "async def f():\n"
            "    get_tool('log_execution_trace')\n"
            "    if get_active_run_recorder() is not None:\n"
            "        return {}\n",
            [2],
        ),
        (
            "async def f():\n"
            "    if unrelated_value is not None:\n"
            "        return {}\n"
            "    get_tool('log_execution_trace')\n",
            [4],
        ),
    )
    for source, expected_lines in cases:
        assert _unguarded_gate_off_trace_lines(source) == expected_lines

    trees = dict(_router_trees())
    aliased_constructor = RUNTIME_SETUP.with_name("unexpected_alias_constructor.py")
    trees[aliased_constructor] = ast.parse(
        "from contextunity.router.modules.observability.runtime_run_recorder "
        "import RuntimeRunRecorder as recorder\nrecorder()\n"
    )
    try:
        _assert_runtime_evidence_authority_topology(trees)
    except AssertionError:
        pass
    else:
        raise AssertionError("aliased RuntimeRunRecorder construction must fail the topology guard")

    trees = dict(_router_trees())
    trees[GATE_OFF_TRACE_OWNERS[0]] = ast.parse("get_tool('log_execution_trace')\n")
    try:
        _assert_runtime_evidence_authority_topology(trees)
    except AssertionError:
        pass
    else:
        raise AssertionError("gate-off terminal writer must fail the topology guard")


def test_runtime_evidence_authority_topology() -> None:
    _assert_runtime_evidence_authority_topology(dict(_router_trees()))


def test_secured_handlers_delegate_once_to_shared_finalizer() -> None:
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
