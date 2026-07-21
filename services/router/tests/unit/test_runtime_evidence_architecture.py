"""AST guards for the Stage B runtime-evidence authority graph.

These tests intentionally describe the cut-over shape, not the gate-off call
graph.  They prevent a second recorder, finalizer, or Brain trace transport
from being introduced while the migration gate exists.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from pathlib import Path

ROUTER_ROOT = Path(__file__).resolve().parents[2]
ROUTER_PACKAGE = ROUTER_ROOT / "src" / "contextunity" / "router"
EXECUTION_PACKAGE = ROUTER_PACKAGE / "service" / "mixins" / "execution"

RUNTIME_SETUP = EXECUTION_PACKAGE / "runtime_evidence_setup.py"
RUNTIME_FINALIZER = EXECUTION_PACKAGE / "runtime_evidence_finalizer.py"
RUNTIME_RECORDER = ROUTER_PACKAGE / "modules" / "observability" / "runtime_run_recorder.py"
TRACE_TRANSPORT = ROUTER_PACKAGE / "modules" / "tools" / "brain_trace_tools.py"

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


def _is_recorder_close(call: ast.Call) -> bool:
    name = _dotted_name(call.func)
    if not name or not name.endswith(".close"):
        return False
    receiver = name.removesuffix(".close").lower()
    return "recorder" in receiver


def _trace_persistence_aliases(tree: ast.Module) -> tuple[set[str], set[str]]:
    functions: set[str] = set()
    modules: set[str] = set()
    expected_module = "contextunity.router.service.mixins.execution.trace_persistence"
    for node in tree.body:
        is_trace_persistence_import = isinstance(node, ast.ImportFrom) and (
            node.module == expected_module
            or (node.level == 1 and node.module == "trace_persistence")
        )
        if is_trace_persistence_import and isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "log_execution_trace":
                    functions.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == expected_module:
                    modules.add(alias.asname or alias.name)
    return functions, modules


def _calls_trace_persistence(tree: ast.Module, call: ast.Call) -> bool:
    functions, modules = _trace_persistence_aliases(tree)
    name = _dotted_name(call.func)
    if name in functions:
        return True
    return any(name == f"{module}.log_execution_trace" for module in modules)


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


class _GatedTraceWriterVisitor(ast.NodeVisitor):
    def __init__(self, matcher: Callable[[ast.Call], bool]) -> None:
        self._matcher = matcher
        self._none_guard_depth = 0
        self.unguarded: list[ast.Call] = []

    def visit_If(self, node: ast.If) -> None:
        guarded = _is_recorder_none_guard(node.test)
        if guarded:
            self._none_guard_depth += 1
        for child in node.body:
            self.visit(child)
        if guarded:
            self._none_guard_depth -= 1
        for child in node.orelse:
            self.visit(child)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        active_guard_seen = False
        for child in node.body:
            if active_guard_seen:
                self._none_guard_depth += 1
                self.visit(child)
                self._none_guard_depth -= 1
            else:
                self.visit(child)
            if (
                isinstance(child, ast.If)
                and _is_recorder_active_guard(child.test)
                and any(isinstance(item, ast.Return) for item in child.body)
            ):
                active_guard_seen = True

    def visit_Call(self, node: ast.Call) -> None:
        if self._matcher(node) and self._none_guard_depth == 0:
            self.unguarded.append(node)
        self.generic_visit(node)


def _is_gate_off_trace_call(call: ast.Call) -> bool:
    if _call_basename(call) in {"log_execution_trace", "log_trace"}:
        return True
    if _call_basename(call) != "get_tool" or not call.args:
        return False
    first = call.args[0]
    return isinstance(first, ast.Constant) and first.value == "log_execution_trace"


def _is_dynamic_trace_tool_call(call: ast.Call) -> bool:
    if _call_basename(call) != "get_tool" or not call.args:
        return False
    first = call.args[0]
    return isinstance(first, ast.Constant) and first.value == "log_execution_trace"


def _unguarded_gate_off_trace_lines(source: str) -> list[int]:
    visitor = _GatedTraceWriterVisitor(_is_gate_off_trace_call)
    visitor.visit(ast.parse(source))
    return [call.lineno for call in visitor.unguarded]


def test_gated_writer_visitor_is_non_vacuous() -> None:
    cases = (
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


def test_runtime_recorder_has_one_central_construction_authority() -> None:
    constructions: list[tuple[Path, ast.Call]] = []
    for path, tree in _router_trees():
        for call in _calls(tree):
            if _call_basename(call) == "RuntimeRunRecorder":
                constructions.append((path, call))

    assert len(constructions) == 1, (
        "RuntimeRunRecorder must be constructed exactly once by the central "
        f"runtime setup; found {_locations(constructions)}"
    )
    assert constructions[0][0] == RUNTIME_SETUP


def test_only_shared_finalizer_closes_the_runtime_recorder() -> None:
    violations: list[tuple[Path, ast.Call]] = []
    implementation_paths = {RUNTIME_FINALIZER, RUNTIME_RECORDER}
    for path, tree in _router_trees():
        if path in implementation_paths:
            continue
        for call in _calls(tree):
            if _is_recorder_close(call):
                violations.append((path, call))

    assert not violations, (
        "RunRecorder.close must be owned by runtime_evidence_finalizer; "
        f"unexpected calls: {_locations(violations)}"
    )


def test_trace_persistence_has_one_shared_finalizer_caller() -> None:
    callers: list[tuple[Path, ast.Call]] = []
    for path, tree in _router_trees():
        for call in _calls(tree):
            if _calls_trace_persistence(tree, call):
                callers.append((path, call))

    assert callers, "runtime_evidence_finalizer must call trace_persistence.log_execution_trace"
    assert {path for path, _ in callers} == {RUNTIME_FINALIZER}, (
        "Only runtime_evidence_finalizer may call trace_persistence.log_execution_trace; "
        f"found {_locations(callers)}"
    )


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


def test_brain_log_trace_has_one_transport_authority() -> None:
    calls: list[tuple[Path, ast.Call]] = []
    for path, tree in _router_trees():
        for call in _calls(tree):
            if _call_basename(call) == "log_trace":
                calls.append((path, call))

    assert calls, "brain_trace_tools must remain the Brain log_trace transport authority"
    assert {path for path, _ in calls} == {TRACE_TRANSPORT}, (
        f"BrainClient.log_trace may only be called by brain_trace_tools; found {_locations(calls)}"
    )


def test_gate_off_trace_owners_run_only_without_an_active_recorder() -> None:
    violations: list[tuple[Path, ast.Call]] = []
    owners: set[Path] = set()
    for path, tree in _router_trees():
        if not any(_is_dynamic_trace_tool_call(call) for call in _calls(tree)):
            continue
        owners.add(path)
        visitor = _GatedTraceWriterVisitor(_is_dynamic_trace_tool_call)
        visitor.visit(tree)
        violations.extend((path, call) for call in visitor.unguarded)

    assert owners == set(GATE_OFF_TRACE_OWNERS), (
        "Dynamic Brain trace writers must remain the two characterized gate-off owners; "
        f"found {[path.relative_to(ROUTER_ROOT).as_posix() for path in sorted(owners)]}"
    )
    assert not violations, (
        "Gate-off dispatcher/router_reflect tracing must be nested under an explicit "
        f"active-recorder-is-None guard; found {_locations(violations)}"
    )
