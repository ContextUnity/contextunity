"""AST-based testing boundary guard for ``tests/integration_inproc/``.

Enforces that in-process integration tests use cohesive domain harnesses
(``RouterHarness``, ``BrainHarness``) rather than spawning raw
``grpc.aio.server`` or ``grpc.aio.insecure_channel`` instances directly.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from functools import cache

import pytest

from tests.contracts._architecture_scan import MONOREPO_ROOT, collect_python_files, relative_to_repo

pytestmark = pytest.mark.contract

INPROC_TESTS_DIR = MONOREPO_ROOT / "tests" / "integration_inproc"

_FORBIDDEN_GRPC_AIO_TARGETS: frozenset[tuple[str, ...]] = frozenset(
    {
        ("grpc", "aio", "server"),
        ("grpc", "aio", "insecure_channel"),
    }
)

# Permanent transport-owning harness and shared fixture modules under tests/integration_inproc/.
HARNESS_OWNER_PATHS: frozenset[str] = frozenset(
    {
        "tests/integration_inproc/brain/harness.py",
        "tests/integration_inproc/conftest.py",
        "tests/integration_inproc/router/harness.py",
        "tests/integration_inproc/router_brain_fixtures.py",
        "tests/integration_inproc/router_registration_push_support.py",
        "tests/integration_inproc/router_security_tools_grpc_support.py",
        "tests/integration_inproc/router_shield_client_grpc_support.py",
        "tests/integration_inproc/shield/tenant_transport_context.py",
    }
)

# Frozen bidirectional ratchet of remaining unmigrated legacy test files.
# Strictly excludes all P-301 migrated/decomposed files and any newly added tests.
LEGACY_UNMIGRATED_ALLOWLIST: frozenset[str] = frozenset(
    {
        "tests/integration_inproc/brain/test_brain_central_server_inproc.py",
        "tests/integration_inproc/brain/test_cell_edge_handlers.py",
        "tests/integration_inproc/brain/test_embedding_queue_rpc_inproc.py",
        "tests/integration_inproc/brain/test_engram_operation_receipts_inproc.py",
        "tests/integration_inproc/brain/test_engram_scope_authority.py",
        "tests/integration_inproc/brain/test_engram_view_inproc.py",
        "tests/integration_inproc/brain/test_get_traces_handler.py",
        "tests/integration_inproc/brain/test_interceptors.py",
        "tests/integration_inproc/brain/test_knowledge_handlers_inproc.py",
        "tests/integration_inproc/brain/test_knowledge_handlers_purge_policy_inproc.py",
        "tests/integration_inproc/brain/test_knowledge_handlers_source_lifecycle_inproc.py",
        "tests/integration_inproc/brain/test_memory_handlers.py",
        "tests/integration_inproc/brain/test_retrieve_context_inproc.py",
        "tests/integration_inproc/brain/test_synapse_handlers_inproc.py",
        "tests/integration_inproc/brain/test_trace_artifact_handlers_inproc.py",
        "tests/integration_inproc/core/test_compiler_exceptions_inproc.py",
        "tests/integration_inproc/core/test_grpc_standard_health_inproc.py",
        "tests/integration_inproc/core/test_grpc_utils_inproc.py",
        "tests/integration_inproc/core/test_router_client_service_auth_inproc.py",
        "tests/integration_inproc/core/test_service_health_reader_inproc.py",
        "tests/integration_inproc/forge/test_debug_case_cli.py",
        "tests/integration_inproc/forge/test_forge_brain_admin_client.py",
        "tests/integration_inproc/router/test_multi_graph_manifest_inproc.py",
        "tests/integration_inproc/test_auth_stage_b_e2e.py",
        "tests/integration_inproc/test_blackboard_smoke_command.py",
        "tests/integration_inproc/test_braincell_canonical_surface_inproc.py",
        "tests/integration_inproc/test_execute_dispatcher_authorization_inproc.py",
        "tests/integration_inproc/test_graph_first_composite_boundaries.py",
        "tests/integration_inproc/test_graph_first_composite_performance.py",
        "tests/integration_inproc/test_graph_first_independent_proof.py",
        "tests/integration_inproc/test_graph_first_transport_reuse.py",
        "tests/integration_inproc/test_local_supervisor_brain_smoke.py",
        "tests/integration_inproc/test_router_interceptor_auth_grpc.py",
        "tests/integration_inproc/test_router_trace_projection.py",
        "tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py",
        "tests/integration_inproc/test_service_health_projection.py",
        "tests/integration_inproc/test_shield_inproc_grpc.py",
        "tests/integration_inproc/test_shield_trace_artifacts_inproc.py",
        "tests/integration_inproc/test_stream_executor_inproc.py",
        "tests/integration_inproc/test_tenant_agent_memory_commands.py",
        "tests/integration_inproc/worker/test_worker_service_inproc.py",
    }
)


class _RawGrpcAioCallVisitor(ast.NodeVisitor):
    """Scope-aware AST visitor detecting aliased ``grpc.aio.server`` and ``insecure_channel`` calls."""

    def __init__(self) -> None:
        self._scopes: list[dict[str, tuple[str, ...]]] = [{}]
        self.violations: list[tuple[int, str]] = []

    def _bind(self, name: str, target: tuple[str, ...] | None) -> None:
        self._scopes[-1][name] = target if target is not None else ()

    def _resolve(self, node: ast.AST) -> tuple[str, ...]:
        attrs: list[str] = []
        current: ast.AST = node
        while isinstance(current, ast.Attribute):
            attrs.append(current.attr)
            current = current.value
        if not isinstance(current, ast.Name):
            return ()
        head = current.id
        for scope in reversed(self._scopes):
            if head in scope:
                bound = scope[head]
                return (*bound, *reversed(attrs)) if bound else ()
        return ()

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._bind(node.name, None)
        all_args = (
            *node.args.posonlyargs,
            *node.args.args,
            *node.args.kwonlyargs,
            *(a for a in (node.args.vararg, node.args.kwarg) if a is not None),
        )
        header_nodes = (
            *node.decorator_list,
            *node.args.defaults,
            *(d for d in node.args.kw_defaults if d is not None),
            *(a.annotation for a in all_args if a.annotation is not None),
            *((node.returns,) if node.returns is not None else ()),
        )
        for expr in header_nodes:
            self.visit(expr)
        self._scopes.append({arg.arg: () for arg in all_args})
        for stmt in node.body:
            self.visit(stmt)
        self._scopes.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._bind(node.name, None)
        for expr in (*node.decorator_list, *node.bases, *node.keywords):
            self.visit(expr)
        self._scopes.append({})
        for stmt in node.body:
            self.visit(stmt)
        self._scopes.pop()

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname is not None:
                self._bind(alias.asname, tuple(alias.name.split(".")))
            else:
                top = alias.name.split(".", 1)[0]
                self._bind(top, (top,))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level != 0 or not node.module:
            for alias in node.names:
                if alias.name != "*":
                    self._bind(alias.asname or alias.name, None)
            return
        module_parts = tuple(node.module.split("."))
        for alias in node.names:
            if alias.name == "*":
                continue
            self._bind(alias.asname or alias.name, (*module_parts, alias.name))

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        resolved = self._resolve(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self._bind(target.id, resolved if resolved else None)
            else:
                self.visit(target)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit(node.annotation)
        if node.value is not None:
            self.visit(node.value)
        resolved = self._resolve(node.value) if node.value is not None else ()
        if isinstance(node.target, ast.Name):
            self._bind(node.target.id, resolved if resolved else None)
        else:
            self.visit(node.target)

    def visit_Call(self, node: ast.Call) -> None:
        resolved = self._resolve(node.func)
        if resolved in _FORBIDDEN_GRPC_AIO_TARGETS:
            self.violations.append((node.lineno, ".".join(resolved)))
        self.generic_visit(node)


def raw_grpc_aio_violations(tree: ast.AST) -> list[tuple[int, str]]:
    """Collect ``(line, canonical_target)`` calls to raw ``grpc.aio`` server/channel APIs."""
    visitor = _RawGrpcAioCallVisitor()
    visitor.visit(tree)
    return sorted(visitor.violations)


@dataclass(frozen=True)
class _RatchetReport:
    unallowlisted_violations: tuple[str, ...]
    stale_legacy_entries: tuple[str, ...]
    missing_legacy_entries: tuple[str, ...]
    missing_owner_entries: tuple[str, ...]
    overlapping_entries: tuple[str, ...]


def _evaluate_boundary_ratchet(
    *,
    violations_by_path: Mapping[str, Sequence[tuple[int, str]]],
    existing_paths: AbstractSet[str],
    owner_paths: AbstractSet[str],
    legacy_allowlist: AbstractSet[str],
) -> _RatchetReport:
    overlapping = tuple(sorted(owner_paths & legacy_allowlist))
    missing_owners = tuple(sorted(path for path in owner_paths if path not in existing_paths))
    missing_legacy = tuple(sorted(path for path in legacy_allowlist if path not in existing_paths))
    stale_legacy = tuple(
        sorted(path for path in legacy_allowlist if path in existing_paths and not violations_by_path.get(path))
    )
    allowed = owner_paths | legacy_allowlist
    unallowlisted = tuple(
        f"{path}:{line}: raw {target}() call outside domain harness"
        for path in sorted(violations_by_path)
        if path not in allowed
        for line, target in violations_by_path[path]
    )
    return _RatchetReport(
        unallowlisted_violations=unallowlisted,
        stale_legacy_entries=stale_legacy,
        missing_legacy_entries=missing_legacy,
        missing_owner_entries=missing_owners,
        overlapping_entries=overlapping,
    )


@cache
def _scan_inproc_ratchet() -> _RatchetReport:
    python_files = collect_python_files(INPROC_TESTS_DIR)
    existing_paths: set[str] = set()
    violations_by_path: dict[str, list[tuple[int, str]]] = {}
    for filepath in python_files:
        rel_path = relative_to_repo(filepath)
        existing_paths.add(rel_path)
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        file_violations = raw_grpc_aio_violations(tree)
        if file_violations:
            violations_by_path[rel_path] = file_violations
    return _evaluate_boundary_ratchet(
        violations_by_path=violations_by_path,
        existing_paths=existing_paths,
        owner_paths=HARNESS_OWNER_PATHS,
        legacy_allowlist=LEGACY_UNMIGRATED_ALLOWLIST,
    )


def test_inproc_tests_do_not_bypass_domain_harnesses() -> None:
    """In-process tests must use RouterHarness/BrainHarness instead of raw grpc.aio calls."""
    report = _scan_inproc_ratchet()
    assert report.unallowlisted_violations == (), (
        "Direct grpc.aio.server / grpc.aio.insecure_channel calls found outside allowed harness owners.\n"
        "Use RouterHarness (tests/integration_inproc/router/harness.py) or "
        "BrainHarness (tests/integration_inproc/brain/harness.py):\n" + "\n".join(report.unallowlisted_violations)
    )


def test_legacy_unmigrated_allowlist_has_no_stale_or_migrated_entries() -> None:
    """Bidirectional ratchet: allowlists stay disjoint, live, and free of migrated files."""
    report = _scan_inproc_ratchet()
    assert report.overlapping_entries == (), (
        "Paths cannot belong to both HARNESS_OWNER_PATHS and LEGACY_UNMIGRATED_ALLOWLIST:\n"
        + "\n".join(report.overlapping_entries)
    )
    assert report.missing_owner_entries == (), "HARNESS_OWNER_PATHS contains non-existent files:\n" + "\n".join(
        report.missing_owner_entries
    )
    assert report.missing_legacy_entries == (), (
        "LEGACY_UNMIGRATED_ALLOWLIST contains deleted files (remove them):\n" + "\n".join(report.missing_legacy_entries)
    )
    assert report.stale_legacy_entries == (), (
        "LEGACY_UNMIGRATED_ALLOWLIST contains migrated files with no raw grpc.aio calls (remove them):\n"
        + "\n".join(report.stale_legacy_entries)
    )


@pytest.mark.parametrize(
    "source",
    [
        'import grpc\ngrpc.aio.server()\ngrpc.aio.insecure_channel("127.0.0.1:0")',
        'import grpc as g\ng.aio.server()\ng.aio.insecure_channel("127.0.0.1:0")',
        'import grpc.aio\ngrpc.aio.server()\ngrpc.aio.insecure_channel("127.0.0.1:0")',
        'import grpc.aio as a\na.server()\na.insecure_channel("127.0.0.1:0")',
        'from grpc import aio\naio.server()\naio.insecure_channel("127.0.0.1:0")',
        'from grpc import aio as a\na.server()\na.insecure_channel("127.0.0.1:0")',
        'from grpc.aio import server, insecure_channel\nserver()\ninsecure_channel("127.0.0.1:0")',
        'from grpc.aio import server as make_srv, insecure_channel as open_ch\nmake_srv()\nopen_ch("127.0.0.1:0")',
        'def boot() -> None:\n    import grpc.aio as ga\n    s = ga.server\n    c = ga.insecure_channel\n    s()\n    c("x")',
    ],
)
def test_ast_scanner_detects_all_grpc_aio_import_and_alias_forms(source: str) -> None:
    """Scanner catches every grpc.aio import, alias, and local rebinding form."""
    detected = [target for _, target in raw_grpc_aio_violations(ast.parse(source))]
    assert detected == ["grpc.aio.server", "grpc.aio.insecure_channel"]


@pytest.mark.parametrize(
    "source",
    [
        "def server() -> None:\n    pass\nserver()\n",
        'from custom_helpers import server, insecure_channel\nserver()\ninsecure_channel("127.0.0.1:0")\n',
        "from grpc.aio import server\ndef run(server: object) -> None:\n    server()\n",
        'import grpc\ngrpc.server(None)\ngrpc.insecure_channel("127.0.0.1:0")\n',
        'harness.server()\nfake_aio.insecure_channel("127.0.0.1:0")\n',
    ],
)
def test_ast_scanner_ignores_non_grpc_helpers_and_shadowed_names(source: str) -> None:
    """Scanner produces zero false positives on unrelated or shadowed helpers."""
    assert raw_grpc_aio_violations(ast.parse(source)) == []


def test_boundary_ratchet_fails_closed_on_new_violations_and_stale_allowlist() -> None:
    """Ratchet reports unallowlisted calls, stale or deleted allowlist entries, and overlaps."""
    report = _evaluate_boundary_ratchet(
        violations_by_path={
            "harness.py": [(10, "grpc.aio.server")],
            "legacy_active.py": [(20, "grpc.aio.insecure_channel")],
            "new_bypass.py": [(30, "grpc.aio.server")],
        },
        existing_paths={"harness.py", "legacy_active.py", "legacy_migrated.py", "new_bypass.py"},
        owner_paths={"harness.py", "missing_owner.py"},
        legacy_allowlist={"harness.py", "legacy_active.py", "legacy_migrated.py", "legacy_deleted.py"},
    )
    assert report.unallowlisted_violations == ("new_bypass.py:30: raw grpc.aio.server() call outside domain harness",)
    assert report.stale_legacy_entries == ("legacy_migrated.py",)
    assert report.missing_legacy_entries == ("legacy_deleted.py",)
    assert report.missing_owner_entries == ("missing_owner.py",)
    assert report.overlapping_entries == ("harness.py",)
