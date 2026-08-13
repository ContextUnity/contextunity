"""Shared local MCP Brain lifecycle contracts."""

from __future__ import annotations

import ast
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest


class _FakeProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = 0

    def kill(self) -> None:
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        assert self.returncode is not None
        return self.returncode


def test_runtime_acquisition_rejects_malformed_state_before_probe_or_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "pid": "not-an-integer",
                "process_identity": "proc-7001",
                "leases": {},
            }
        )
    )

    def reject_probe(_endpoint: str) -> tuple[bool, str]:
        pytest.fail("invalid state must fail before endpoint probing")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", reject_probe)
    original = state_path.read_bytes()

    with pytest.raises(RuntimeError, match="runtime state is invalid"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)

    assert state_path.read_bytes() == original


def test_write_contract_fingerprint_covers_admission_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    guard_module = "contextunity.forge.mcp"
    assert "write_contract.py" in dict(runtime._WRITE_CONTRACT_SOURCES)[guard_module]
    signatures = {
        module_name: [(module_name, "module.py", "baseline")] for module_name in runtime._WRITE_CONTRACT_MODULES
    }

    def embedding_profile() -> dict[str, object]:
        return {"model": "test"}

    def source_signature(
        module_name: str,
        _relative_paths: tuple[str, ...],
    ) -> list[tuple[str, str, str]]:
        return signatures[module_name]

    monkeypatch.setattr(runtime, "_embedding_profile", embedding_profile)
    monkeypatch.setattr(runtime, "_source_signature", source_signature)

    before = runtime._runtime_fingerprint()
    signatures[guard_module] = [(guard_module, "write_contract.py", "changed")]

    assert runtime._runtime_fingerprint() != before


def test_write_contract_fingerprint_covers_capacity_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(runtime, "_embedding_profile", lambda: {"model": "test"})

    def source_signature(
        module_name: str,
        _paths: tuple[str, ...],
    ) -> list[tuple[str, str, str]]:
        return [(module_name, "module.py", "baseline")]

    monkeypatch.setattr(
        runtime,
        "_source_signature",
        source_signature,
    )
    capacity = {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4}
    monkeypatch.setattr(runtime, "_runtime_capacity_state", lambda: capacity.copy())
    before = runtime._runtime_fingerprint()
    capacity["global_limit"] = 13
    monkeypatch.setattr(runtime, "_runtime_capacity_state", lambda: capacity.copy())

    assert runtime._runtime_fingerprint() != before


def test_write_contract_fingerprint_covers_scheduling_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(runtime, "_embedding_profile", lambda: {"model": "test"})
    monkeypatch.setattr(
        runtime,
        "_source_signature",
        lambda module_name, _paths: [(module_name, "module.py", "baseline")],
    )
    scheduling = {
        "code_map_refresh_quiet_delay_ms": 300,
        "code_map_refresh_max_delay_ms": 2000,
        "jobs_idle_poll_ms": 100,
    }
    monkeypatch.setattr(runtime, "_runtime_scheduling_state", lambda: scheduling.copy())
    before = runtime._runtime_fingerprint()
    scheduling["jobs_idle_poll_ms"] = 101

    assert runtime._runtime_fingerprint() != before


def test_write_contract_fingerprint_covers_cache_reuse_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(runtime, "_embedding_profile", lambda: {"model": "test"})
    monkeypatch.setattr(
        runtime,
        "_source_signature",
        lambda module_name, _paths: [(module_name, "module.py", "baseline")],
    )
    scheduling = {
        "code_map_refresh_quiet_delay_ms": 300,
        "code_map_refresh_max_delay_ms": 2000,
        "jobs_idle_poll_ms": 100,
        "code_map_cache_reuse_enabled": False,
    }
    monkeypatch.setattr(runtime, "_runtime_scheduling_state", lambda: scheduling.copy())

    before = runtime._runtime_fingerprint()
    scheduling["code_map_cache_reuse_enabled"] = True

    assert runtime._runtime_fingerprint() != before


def test_embedding_profile_resolves_sqlite_path_from_brain_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextunity.brain.core.config.main as brain_config
    from contextunity.cli.local import mcp_brain_runtime as runtime

    resolved_path = Path("~/runtime/brain.sqlite3").expanduser().resolve()
    monkeypatch.setattr(
        brain_config,
        "load_config",
        lambda: type(
            "Config",
            (),
            {
                "embeddings": type("Embeddings", (), {"model_dump": lambda _self, **_kwargs: {"model": "test"}})(),
                "postgres": type("Postgres", (), {"vector_dim": 3})(),
                "sqlite_path": "~/runtime/brain.sqlite3",
            },
        )(),
    )

    profile = runtime._embedding_profile()

    assert profile is not None
    assert profile["sqlite_path"] == str(resolved_path)


def test_distinct_resolved_sqlite_paths_cannot_acquire_write_leases_on_one_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    profile: dict[str, object] = {"model": "test", "sqlite_path": "/tmp/first.sqlite3"}
    process = _FakeProcess(7103)
    reachable = False

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        reachable = True
        return process

    monkeypatch.setattr(runtime, "_embedding_profile", lambda: profile.copy())
    monkeypatch.setattr(
        runtime,
        "_source_signature",
        lambda module_name, _paths: [(module_name, "module.py", "baseline")],
    )
    monkeypatch.setattr(
        runtime,
        "_runtime_scheduling_state",
        lambda: {
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (reachable, "ready"))
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda _pid, _identity: None)

    first = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    profile["sqlite_path"] = "/tmp/second.sqlite3"
    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert first.write_enabled
    first.release()


def test_write_contract_inventory_closes_over_forge_runtime_inputs() -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    sources = dict(runtime._WRITE_CONTRACT_SOURCES)
    assert "contextunity.cli.config" in sources
    assert {"capacity.py", "server.py", "write_contract.py"} <= set(sources["contextunity.forge.mcp"])
    assert "repository_fencing.py" in sources["contextunity.forge.jobs"]
    assert {
        "contextunity.forge.config",
        "contextunity.forge.workspace.checkpoint_job_admission",
        "contextunity.forge.workspace.identity",
        "contextunity.forge.workspace.source_snapshot",
    } <= set(sources)


def test_write_contract_inventory_covers_brain_write_owner_classes() -> None:
    from contextunity.brain.storage.sqlite.store import SqliteBrainStore
    from contextunity.cli.local import mcp_brain_runtime as runtime

    sources = dict(runtime._WRITE_CONTRACT_SOURCES)
    assert {
        "contextunity.brain.source_lifecycle",
        "contextunity.brain.storage.sqlite",
        "contextunity.brain.service.local",
    } <= set(sources)
    store_path = Path(__file__).parents[3] / "services/brain/src/contextunity/brain/storage/sqlite/store.py"
    store = next(
        node
        for node in ast.parse(store_path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.ClassDef) and node.name == "SqliteBrainStore"
    )
    # The import source, not the class-name convention, is authoritative.
    imports = {
        alias.asname or alias.name: f"{node.module.rsplit('.', maxsplit=1)[-1]}.py"
        for node in ast.walk(ast.parse(store_path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module is not None
        for alias in node.names
        if alias.name.endswith("Mixin")
    }
    composed_modules = {imports[base.id] for base in store.bases if isinstance(base, ast.Name) and base.id in imports}
    read_only_owners = {
        "_cell_edges_traversal.py",
        "search.py",
        "document_graph.py",
        "_source_lifecycle_read.py",
    }
    assert composed_modules - read_only_owners <= set(sources["contextunity.brain.storage.sqlite"])
    # ``CellEdgesMixin`` is only the public composition facade.  Follow its
    # inheritance chain to the durable create/revise layer rather than treating
    # direct ``SqliteBrainStore`` bases as the complete persistence surface.
    expected_sqlite_owners = {
        "store.py",
        "schema.py",
        "connection.py",
        "cell_edges.py",
        "_cell_edges_mutations.py",
        "_cell_edges_mutation_results.py",
        "_cell_edges_validation.py",
        "_cell_edges_projection.py",
        "source_lifecycle.py",
        "_source_lifecycle_ingest.py",
        "_source_lifecycle_graph_cells.py",
        "_source_lifecycle_delete.py",
        "_source_lifecycle_purge.py",
        "_source_lifecycle_purge_dependencies.py",
        "_source_lifecycle_common.py",
        "graph_enrichment.py",
        "cells.py",
        "conversation_history.py",
        "trace_artifacts.py",
        "traces.py",
        "udb.py",
        "blackboard.py",
        "synapses.py",
        "outcomes.py",
        "embedding_jobs.py",
        "_schema_braincell_hashes.py",
    }
    composed_sqlite_owners = {
        f"{base.__module__.rsplit('.', maxsplit=1)[-1]}.py"
        for base in SqliteBrainStore.__mro__
        if base.__module__.startswith("contextunity.brain.storage.sqlite.")
    }
    store_imports = {
        f"{node.module.rsplit('.', maxsplit=1)[-1]}.py"
        for node in ast.walk(ast.parse(store_path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    mutation_path = store_path.with_name("_cell_edges_mutations.py")
    mutation_imports = {
        f"{node.module.rsplit('.', maxsplit=1)[-1]}.py"
        for node in ast.walk(ast.parse(mutation_path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    purge_path = store_path.with_name("_source_lifecycle_purge.py")
    purge_imports = {
        f"{node.module.rsplit('.', maxsplit=1)[-1]}.py"
        for node in ast.walk(ast.parse(purge_path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    # The canonical closure is the mutating composed MRO plus the exact persistent
    # delegates reached by imports. Traversal, search, and the private graph
    # reader are verified read-only.
    persistent_delegates = {
        "schema.py",
        "_schema_braincell_hashes.py",
        "_cell_edges_mutation_results.py",
        "_source_lifecycle_purge_dependencies.py",
    }
    assert {"schema.py", "_schema_braincell_hashes.py"} <= store_imports
    assert "_cell_edges_mutation_results.py" in mutation_imports
    assert "_source_lifecycle_purge_dependencies.py" in purge_imports
    assert read_only_owners <= composed_sqlite_owners
    assert expected_sqlite_owners == (
        composed_sqlite_owners - read_only_owners | persistent_delegates
    )
    assert set(sources["contextunity.brain.storage.sqlite"]) == expected_sqlite_owners
    # Store startup invokes these persistent delegates directly; neither is an
    # MRO base, so MRO closure alone cannot fence their durable writes.
    assert {"_schema_braincell_hashes.py"} <= set(sources["contextunity.brain.storage.sqlite"])
    assert "contextunity.brain.storage.user_facts_guard" in sources
    # Startup calls these persistent delegates directly; neither participates in
    # the store MRO, so an MRO-only inventory would leave their writes unfenced.


@pytest.mark.parametrize(
    "omitted_owner",
    (
        "store.py",
        "schema.py",
        "connection.py",
        "cell_edges.py",
        "_cell_edges_mutations.py",
        "_cell_edges_mutation_results.py",
        "_cell_edges_validation.py",
        "_cell_edges_projection.py",
        "source_lifecycle.py",
        "_source_lifecycle_ingest.py",
        "_source_lifecycle_graph_cells.py",
        "_source_lifecycle_delete.py",
        "_source_lifecycle_purge.py",
        "_source_lifecycle_purge_dependencies.py",
        "_source_lifecycle_common.py",
        "graph_enrichment.py",
        "cells.py",
        "conversation_history.py",
        "trace_artifacts.py",
        "traces.py",
        "udb.py",
        "blackboard.py",
        "synapses.py",
        "outcomes.py",
        "embedding_jobs.py",
        "_schema_braincell_hashes.py",
    ),
)
def test_write_contract_inventory_rejects_removing_any_sqlite_write_owner(
    omitted_owner: str,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    required_owners = {
        "store.py",
        "schema.py",
        "connection.py",
        "cell_edges.py",
        "_cell_edges_mutations.py",
        "_cell_edges_mutation_results.py",
        "_cell_edges_validation.py",
        "_cell_edges_projection.py",
        "source_lifecycle.py",
        "_source_lifecycle_ingest.py",
        "_source_lifecycle_graph_cells.py",
        "_source_lifecycle_delete.py",
        "_source_lifecycle_purge.py",
        "_source_lifecycle_purge_dependencies.py",
        "_source_lifecycle_common.py",
        "graph_enrichment.py",
        "cells.py",
        "conversation_history.py",
        "trace_artifacts.py",
        "traces.py",
        "udb.py",
        "blackboard.py",
        "synapses.py",
        "outcomes.py",
        "embedding_jobs.py",
        "_schema_braincell_hashes.py",
    }
    inventory = set(dict(runtime._WRITE_CONTRACT_SOURCES)["contextunity.brain.storage.sqlite"])

    inventory.remove(omitted_owner)

    with pytest.raises(AssertionError):
        assert inventory == required_owners


@pytest.mark.parametrize(
    "relative_path",
    (
        "cells.py",
        "source_lifecycle.py",
        "graph_enrichment.py",
        "_source_lifecycle_ingest.py",
        "store.py",
        "_cell_edges_mutations.py",
        "_cell_edges_mutation_results.py",
        "_schema_braincell_hashes.py",
        "user_facts_guard.py",
        "services/local.py",
    ),
)
def test_write_contract_fingerprint_covers_brain_storage_and_lifecycle_writers(
    monkeypatch: pytest.MonkeyPatch,
    relative_path: str,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    signatures = {
        module_name: [(module_name, path, "baseline") for path in relative_paths or ("module.py",)]
        for module_name, relative_paths in runtime._WRITE_CONTRACT_SOURCES
    }
    target_module, target_path = (
        ("contextunity.brain.service.local", "module.py")
        if relative_path == "services/local.py"
        else ("contextunity.brain.storage.user_facts_guard", "module.py")
        if relative_path == "user_facts_guard.py"
        else ("contextunity.brain.storage.sqlite", relative_path)
    )
    monkeypatch.setattr(runtime, "_embedding_profile", lambda: {"model": "test"})
    monkeypatch.setattr(runtime, "_source_signature", lambda module_name, _paths: signatures[module_name])

    before = runtime._runtime_fingerprint()
    signatures[target_module] = [
        (module_name, path, "changed" if path == target_path else digest)
        for module_name, path, digest in signatures[target_module]
    ]

    assert runtime._runtime_fingerprint() != before


def test_write_contract_package_inventory_resolves_only_exact_files() -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    assert dict(runtime._WRITE_CONTRACT_SOURCES)["contextunity.forge.documentation"] == (
        "__init__.py",
        "contracts.py",
        "jobs.py",
        "models.py",
        "normalization.py",
        "refresh.py",
        "service.py",
        "sources.py",
    )
    for module_name, relative_paths in runtime._WRITE_CONTRACT_SOURCES:
        signature = runtime._source_signature(module_name, relative_paths)
        expected_names = relative_paths or (signature[0][1],)

        assert tuple(item[1] for item in signature) == expected_names
        assert all(len(item[2]) == 64 for item in signature)


@pytest.mark.parametrize("relative_path", ("models.py", "normalization.py"))
def test_write_contract_fingerprint_covers_document_normalization_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    relative_path: str,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    documentation_module = "contextunity.forge.documentation"
    signatures = {
        module_name: [(module_name, path, "baseline") for path in relative_paths or ("module.py",)]
        for module_name, relative_paths in runtime._WRITE_CONTRACT_SOURCES
    }

    def embedding_profile() -> dict[str, object]:
        return {"model": "test"}

    def source_signature(
        module_name: str,
        _relative_paths: tuple[str, ...],
    ) -> list[tuple[str, str, str]]:
        return signatures[module_name]

    monkeypatch.setattr(runtime, "_embedding_profile", embedding_profile)
    monkeypatch.setattr(
        runtime,
        "_source_signature",
        source_signature,
    )

    before = runtime._runtime_fingerprint()
    signatures[documentation_module] = [
        (module_name, path, "changed" if path == relative_path else digest)
        for module_name, path, digest in signatures[documentation_module]
    ]

    assert runtime._runtime_fingerprint() != before


def test_write_contract_fingerprint_covers_all_admission_callers() -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    repository_root = Path(__file__).parents[3]
    source_roots = (
        repository_root / "packages/cli/src/contextunity",
        repository_root / "services/forge/src/contextunity",
    )
    admission_callers: set[str] = set()
    for source_root in source_roots:
        for source_path in source_root.rglob("*.py"):
            parsed = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
            guard_names = {
                alias.asname or alias.name
                for node in ast.walk(parsed)
                if isinstance(node, ast.ImportFrom) and node.module == "contextunity.forge.mcp.write_contract"
                for alias in node.names
                if alias.name in {"require_inherited_local_mcp_write_contract", "require_local_mcp_write_contract"}
            }
            guard_modules = {
                alias.asname or alias.name
                for node in ast.walk(parsed)
                if isinstance(node, ast.Import)
                for alias in node.names
                if alias.name == "contextunity.forge.mcp.write_contract"
            }
            if any(
                isinstance(node, ast.Call)
                and (
                    isinstance(node.func, ast.Name)
                    and node.func.id in guard_names
                    or isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in guard_modules
                    and node.func.attr
                    in {
                        "require_inherited_local_mcp_write_contract",
                        "require_local_mcp_write_contract",
                    }
                )
                for node in ast.walk(parsed)
            ):
                relative = source_path.relative_to(source_root).with_suffix("")
                admission_callers.add("contextunity." + ".".join(relative.parts))

    uncovered = {
        module_name
        for module_name in admission_callers
        if not any(
            module_name == inventory_root or module_name.startswith(f"{inventory_root}.")
            for inventory_root in runtime._WRITE_CONTRACT_MODULES
        )
    }

    assert not uncovered


def test_two_leases_share_one_brain_and_last_release_stops_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    process = _FakeProcess(7101)
    starts: list[int] = []
    stops: list[int] = []
    reachable = False

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        starts.append(process.pid)
        reachable = True
        return process

    def stop(pid: int, _identity: str) -> None:
        nonlocal reachable
        stops.append(pid)
        reachable = False

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)

    first = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    second = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert starts == [7101]
    assert first.runtime_alive()
    reachable = False
    assert not first.runtime_alive()
    reachable = True
    first.release()
    assert stops == []
    second.release()
    assert stops == [7101]


def test_v1_runtime_manifest_is_upgraded_under_lease_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": endpoint,
                "fingerprint": "current",
                "pid": 7101,
                "process_identity": "proc-7101",
                "leases": {},
            }
        )
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(
        runtime,
        "_runtime_capacity_state",
        lambda: {
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
        },
    )
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")

    lease = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)

    state = json.loads(state_path.read_text())
    assert state["schema"] == 2
    assert state["capacity"] == {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4}
    lease.release()


def test_final_owner_reaps_started_brain_through_process_handle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    class _StartedProcess(_FakeProcess):
        terminated = False
        waited = False

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            raise AssertionError("graceful termination should be sufficient")

        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 5.0
            self.waited = True
            self.returncode = 0
            return 0

    process = _StartedProcess(7102)
    reachable = False

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _StartedProcess:
        nonlocal reachable
        reachable = True
        return process

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("final owner must reap through its process handle")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    lease.release()

    assert process.terminated
    assert process.waited
    assert not runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path).exists()


def test_final_owner_reaps_real_subprocess_within_client_grace(tmp_path: Path) -> None:
    """Final release must finish before the MCP client's two-second kill fallback."""
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        process_identity = runtime._process_identity(process.pid)
        borrower_identity = runtime._process_identity(os.getpid())
        assert process_identity is not None
        assert borrower_identity is not None
        state_path.write_text(
            json.dumps(
                {
                    "schema": 2,
                    "endpoint": endpoint,
                    "fingerprint": "current",
                    "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                    "pid": process.pid,
                    "process_identity": process_identity,
                    "leases": {
                        "owner": {
                            "pid": os.getpid(),
                            "process_identity": borrower_identity,
                        }
                    },
                }
            )
        )
        lease = runtime.BrainLease(
            endpoint=endpoint,
            lease_id="owner",
            runtime_dir=tmp_path,
            started=True,
            _owned_process=process,
        )

        started_at = time.monotonic()
        lease.release()

        assert time.monotonic() - started_at < 2.0
        assert process.returncode is not None
        assert not state_path.exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


@pytest.mark.parametrize("compatible", (False, True))
def test_persisted_live_lease_rejects_incompatible_identity_before_writer_state_changes(
    tmp_path: Path,
    compatible: bool,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        endpoint = f"127.0.0.1:{probe.getsockname()[1]}"
    server = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import socket, sys\n"
                "listener = socket.socket()\n"
                "listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
                "listener.bind(('127.0.0.1', int(sys.argv[1])))\n"
                "listener.listen()\n"
                "while True:\n"
                "    connection, _ = listener.accept()\n"
                "    connection.close()\n"
            ),
            endpoint.rsplit(":", maxsplit=1)[1],
        ]
    )
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", int(endpoint.rsplit(":", maxsplit=1)[1])), 0.1):
                    break
            except OSError:
                time.sleep(0.01)
        else:
            pytest.fail("lease-state subprocess did not become reachable")
        fingerprint = runtime.runtime_write_contract_fingerprint()
        if fingerprint == "unavailable":
            pytest.skip("runtime write-contract inputs are unavailable")
        process_identity = runtime._process_identity(server.pid)
        assert process_identity is not None
        state_path.write_text(
            json.dumps(
                {
                    "schema": 2,
                    "endpoint": endpoint,
                    "fingerprint": fingerprint if compatible else "sha256:incompatible",
                    "capacity": runtime._runtime_capacity_state(),
                    "pid": server.pid,
                    "process_identity": process_identity,
                    "leases": {
                        "active": {
                            "pid": server.pid,
                            "process_identity": process_identity,
                            "write_contract": fingerprint if compatible else "sha256:incompatible",
                            "client_name": "real-lease-holder",
                            "acquired_order": 1,
                        }
                    },
                    "lease_sequence": 1,
                }
            ),
            encoding="utf-8",
        )
        initial_state = state_path.read_bytes()
        if not compatible:
            with pytest.raises(RuntimeError, match="write contract is incompatible"):
                runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
            assert state_path.read_bytes() == initial_state
            return
        lease = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            assert lease.write_enabled
            assert state["leases"][lease.lease_id]["write_contract"] == fingerprint
        finally:
            lease.release()
    finally:
        state_path.unlink(missing_ok=True)
        server.terminate()
        server.wait(timeout=5)


def test_incompatible_borrowers_do_not_block_fresh_contract_after_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    fingerprint = "sha256:old"
    reachable = False
    starts: list[int] = []

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        pid = 7001 + len(starts)
        starts.append(pid)
        reachable = True
        return _FakeProcess(pid)

    def stop(_pid: int, _identity: str) -> None:
        nonlocal reachable
        reachable = False

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: fingerprint)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)

    active = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    assert active.write_enabled is True

    fingerprint = "sha256:next"
    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)

    active.release()

    assert not state_path.exists()

    reachable = False

    controlled = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    assert starts == [7001, 7002]
    assert controlled.write_enabled is True
    assert json.loads(state_path.read_text())["fingerprint"] == "sha256:next"
    controlled.release()


def test_conflicting_capacity_rejects_borrower_before_lease_acquisition(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    reachable = False
    capacity = {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4}

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        reachable = True
        return _FakeProcess(7001)

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:current")
    monkeypatch.setattr(runtime, "_runtime_capacity_state", lambda: capacity)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)

    owner = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    initial_state = json.loads(state_path.read_text())
    capacity = {"global_limit": 8, "heavy_limit": 2, "long_poll_limit": 4}

    with pytest.raises(RuntimeError, match="capacity conflicts"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)

    assert json.loads(state_path.read_text()) == initial_state
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: None)
    owner.release()


def test_started_brain_is_stopped_when_state_publication_is_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    class _Interrupted(BaseException):
        pass

    class _StartedProcess(_FakeProcess):
        terminated = False
        waited = False

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            raise AssertionError("graceful termination should be sufficient")

        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 5.0
            self.waited = True
            self.returncode = 0
            return 0

    process = _StartedProcess(7003)
    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)

    def interrupt_state_publication(*_args: object) -> None:
        raise _Interrupted

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("owned child must use process handle")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_start_brain", lambda _log_path: process)
    monkeypatch.setattr(runtime, "_wait_until_reachable", lambda *_args: None)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)
    monkeypatch.setattr(runtime, "_write_state", interrupt_state_publication)

    with pytest.raises(_Interrupted):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert process.terminated
    assert process.waited
    assert not state_path.exists()


def test_reachable_unmanaged_endpoint_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(
        runtime,
        "check_endpoint_reachable",
        lambda _endpoint: (True, "ready"),
    )
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")

    with pytest.raises(RuntimeError, match="not managed by the local MCP runtime"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)


def test_active_runtime_rejects_conflicting_capacity_before_lease_insertion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "capacity": {"global_limit": 8, "heavy_limit": 2, "long_poll_limit": 4},
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    "existing": {
                        "pid": 7002,
                        "process_identity": "proc-7002",
                        "write_contract": "current",
                        "client_name": "existing-client",
                        "acquired_order": 1,
                    }
                },
                "lease_sequence": 1,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")

    with pytest.raises(RuntimeError, match="capacity conflicts"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert set(state["leases"]) == {"existing"}


def test_dead_borrower_lease_is_pruned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {"dead": {"pid": 9999, "process_identity": "gone"}},
            }
        )
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(
        runtime,
        "_process_identity",
        lambda pid: None if pid == 9999 else f"proc-{pid}",
    )

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    state = json.loads(state_path.read_text())
    assert state["schema"] == 2
    assert "dead" not in state["leases"]
    assert len(state["leases"]) == 1
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: None)
    lease.release()
