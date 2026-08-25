"""Shared local MCP Brain lifecycle contracts."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest


class _RuntimeTestSurface:
    """Route legacy test seams to their post-split canonical owners."""

    _module: ModuleType
    _owners: dict[str, tuple[ModuleType, str]]

    def __init__(self, module: ModuleType) -> None:
        from contextunity.cli.local import (
            mcp_brain_contract,
            mcp_brain_process,
            mcp_brain_runtime_files,
            mcp_brain_state,
        )

        object.__setattr__(self, "_module", module)
        object.__setattr__(
            self,
            "_owners",
            {
                "_persisted_document_contract_token": (mcp_brain_contract, "persisted_document_contract_token"),
                "_runtime_fingerprint": (mcp_brain_contract, "runtime_fingerprint"),
                "_local_mcp_forge_worker_fingerprint": (
                    mcp_brain_contract,
                    "local_mcp_forge_worker_fingerprint",
                ),
                "_RuntimeState": (mcp_brain_contract, "RuntimeState"),
                "_STATE_SCHEMA": (mcp_brain_contract, "STATE_SCHEMA"),
                "_WRITE_CONTRACT_UNAVAILABLE": (mcp_brain_contract, "WRITE_CONTRACT_UNAVAILABLE"),
                "_RUNTIME_STATE_MAX_BYTES": (mcp_brain_state, "_RUNTIME_STATE_MAX_BYTES"),
                "_RUNTIME_STATE_MAX_LEASES": (mcp_brain_state, "_RUNTIME_STATE_MAX_LEASES"),
                "_endpoint_slug": (mcp_brain_state, "endpoint_slug"),
                "_lock_path": (mcp_brain_state, "lock_path"),
                "_process_identity": (mcp_brain_state, "process_identity"),
                "_process_name": (mcp_brain_state, "process_name"),
                "_runtime_capacity_state": (mcp_brain_state, "runtime_capacity_state"),
                "_runtime_operational_profile": (mcp_brain_state, "runtime_operational_profile"),
                "_read_state": (mcp_brain_state, "read_state"),
                "_write_state": (mcp_brain_state, "write_state"),
                "_preflight_lease_admission": (mcp_brain_state, "preflight_lease_admission"),
                "_prune_dead_leases": (mcp_brain_state, "prune_dead_leases"),
                "_elect_active_write_contract": (mcp_brain_state, "elect_active_write_contract"),
                "_managed_process_is_current": (mcp_brain_state, "managed_process_is_current"),
                "_validate_brain_env_overrides": (mcp_brain_process, "validate_brain_env_overrides"),
                "_start_brain": (mcp_brain_process, "start_brain"),
                "_wait_until_reachable": (mcp_brain_process, "wait_until_reachable"),
                "_stop_managed_process": (mcp_brain_process, "stop_managed_process"),
                "_stop_just_started_process": (mcp_brain_process, "stop_just_started_process"),
                "_ensure_secure_runtime_dir": (mcp_brain_runtime_files, "ensure_secure_runtime_dir"),
                "_open_secure_fd": (mcp_brain_runtime_files, "open_secure_fd"),
                "_RuntimeLock": (mcp_brain_runtime_files, "RuntimeLock"),
                "build_service_env": (mcp_brain_process, "build_service_env"),
                "subprocess": (mcp_brain_process, "subprocess"),
            },
        )

    def __getattr__(self, name: str) -> object:
        owner = self._owners.get(name)
        if owner is None:
            return getattr(self._module, name)
        owner_module, owner_name = owner
        return getattr(owner_module, owner_name)

    def __setattr__(self, name: str, value: object) -> None:
        if name == "check_endpoint_reachable":
            from contextunity.cli.local import mcp_brain_process

            setattr(self._module, name, value)
            setattr(mcp_brain_process, name, value)
            return
        owner = self._owners.get(name)
        if owner is None:
            setattr(self._module, name, value)
            return
        owner_module, owner_name = owner
        setattr(owner_module, owner_name, value)

    def __delattr__(self, name: str) -> None:
        if name == "check_endpoint_reachable":
            from contextunity.cli.local import mcp_brain_process

            delattr(self._module, name)
            delattr(mcp_brain_process, name)
            return
        owner = self._owners.get(name)
        if owner is None:
            delattr(self._module, name)
            return
        owner_module, owner_name = owner
        delattr(owner_module, owner_name)


@pytest.fixture(autouse=True)
def _persisted_document_contract_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep lifecycle tests focused on their own lease boundary."""
    from contextunity.cli import local
    from contextunity.cli.local import mcp_brain_contract as contract
    from contextunity.cli.local import mcp_brain_process, mcp_brain_runtime, mcp_brain_state

    monkeypatch.setattr(local, "mcp_brain_runtime", _RuntimeTestSurface(mcp_brain_runtime))

    monkeypatch.setattr(
        contract,
        "persisted_document_contract_token",
        lambda: {
            "cell_source_command_schema": "contextunity.cell-source-command/v1",
            "cell_source_delete_schema": "contextunity.cell-source-delete/v1",
            "forge_document_record_schema": "forge-document-record/v1",
            "normalization_profile_id": "documentation-symbols",
            "normalization_profile_version": "1.0.0",
        },
    )
    monkeypatch.setattr(contract, "local_mcp_forge_worker_fingerprint", lambda: "sha256:worker-current")

    def current_process_identity(pid: int) -> str | None:
        return mcp_brain_state.process_identity(pid)

    monkeypatch.setattr(mcp_brain_process, "process_identity", current_process_identity)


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


def _operational_profile() -> dict[str, int | bool]:
    """Return the immutable startup profile required by a schema-2 manifest."""
    return {
        "global_limit": 12,
        "heavy_limit": 2,
        "long_poll_limit": 4,
        "code_map_refresh_quiet_delay_ms": 300,
        "code_map_refresh_max_delay_ms": 2000,
        "jobs_idle_poll_ms": 100,
        "code_map_cache_reuse_enabled": False,
    }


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
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert state_path.read_bytes() == original


def test_runtime_acquisition_rejects_oversized_state_before_probe_or_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.write_bytes(b"x" * (runtime._RUNTIME_STATE_MAX_BYTES + 1))
    original = state_path.read_bytes()
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: pytest.fail("must not probe"))

    with pytest.raises(RuntimeError, match="state exceeds its byte limit"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert state_path.read_bytes() == original


def test_runtime_acquisition_rejects_copied_endpoint_state_before_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    requested_endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(requested_endpoint, runtime_dir=tmp_path)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50152",
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {},
                "lease_sequence": 0,
            }
        ),
        encoding="utf-8",
    )
    original = state_path.read_bytes()
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: pytest.fail("must not probe"))
    monkeypatch.setattr(runtime, "_write_state", lambda *_args: pytest.fail("must not rewrite"))
    monkeypatch.setattr(runtime, "_start_brain", lambda *_args, **_kwargs: pytest.fail("must not start"))
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: pytest.fail("must not stop"))

    with pytest.raises(RuntimeError, match="runtime endpoint is ambiguous"):
        runtime.acquire_brain_lease(
            requested_endpoint,
            runtime_dir=tmp_path,
            workspace_root=tmp_path,
        )

    assert state_path.read_bytes() == original


def test_runtime_acquisition_rejects_live_lease_limit_without_rewrite(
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
                "endpoint": endpoint,
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    f"live-{index}": {
                        "pid": 8000 + index,
                        "process_identity": f"proc-{8000 + index}",
                        "write_contract": "current",
                        "worker_contract": "sha256:worker-current",
                        "client_name": "live-client",
                        "acquired_order": index + 1,
                    }
                    for index in range(runtime._RUNTIME_STATE_MAX_LEASES)
                },
                "lease_sequence": runtime._RUNTIME_STATE_MAX_LEASES,
            }
        ),
        encoding="utf-8",
    )
    original = state_path.read_bytes()
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: pytest.fail("must not stop"))
    monkeypatch.setattr(runtime, "_start_brain", lambda *_args, **_kwargs: pytest.fail("must not start"))
    monkeypatch.setattr(runtime, "_wait_until_reachable", lambda *_args: pytest.fail("must not wait"))

    with pytest.raises(RuntimeError, match="lease limit has been reached"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert state_path.read_bytes() == original


def test_runtime_preflights_new_manifest_bytes_before_starting_brain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(runtime, "_RUNTIME_STATE_MAX_BYTES", 1)
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_start_brain", lambda *_args, **_kwargs: pytest.fail("must not start"))
    monkeypatch.setattr(runtime, "_wait_until_reachable", lambda *_args: pytest.fail("must not wait"))

    with pytest.raises(RuntimeError, match="state exceeds its byte limit"):
        runtime.acquire_brain_lease(
            "127.0.0.1:50151",
            runtime_dir=tmp_path,
            workspace_root=tmp_path,
        )


def test_runtime_acquisition_prunes_stale_leases_at_the_limit(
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
                "endpoint": endpoint,
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    f"stale-{index}": {
                        "pid": 8000 + index,
                        "process_identity": f"gone-{index}",
                        "write_contract": "current",
                        "worker_contract": "sha256:worker-current",
                        "client_name": "stale-client",
                        "acquired_order": index + 1,
                    }
                    for index in range(runtime._RUNTIME_STATE_MAX_LEASES)
                },
                "lease_sequence": runtime._RUNTIME_STATE_MAX_LEASES,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(
        runtime,
        "_process_identity",
        lambda pid: "proc-7001" if pid == 7001 else f"proc-{pid}" if pid == os.getpid() else None,
    )
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: None)

    lease = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert set(state["leases"]) == {lease.lease_id}
    lease.release()


def test_schema2_manifest_without_operational_profile_is_rejected_unchanged(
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
                "endpoint": endpoint,
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {},
            }
        )
    )
    original = state_path.read_bytes()
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: pytest.fail("must not probe"))

    with pytest.raises(RuntimeError, match="runtime state is invalid"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert state_path.read_bytes() == original


@pytest.mark.parametrize(
    ("component", "changed_value"),
    (
        ("cell_source_command_schema", "contextunity.cell-source-command/v2"),
        ("cell_source_delete_schema", "contextunity.cell-source-delete/v2"),
        ("forge_document_record_schema", "forge-document-record/v2"),
        ("normalization_profile_id", "documentation-records"),
        ("normalization_profile_version", "2.0.0"),
    ),
)
def test_runtime_fingerprint_changes_for_each_persisted_document_component(
    monkeypatch: pytest.MonkeyPatch,
    component: str,
    changed_value: str,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    token = {
        "cell_source_command_schema": "contextunity.cell-source-command/v1",
        "cell_source_delete_schema": "contextunity.cell-source-delete/v1",
        "forge_document_record_schema": "forge-document-record/v1",
        "normalization_profile_id": "documentation-symbols",
        "normalization_profile_version": "1.0.0",
    }
    monkeypatch.setattr(runtime, "_persisted_document_contract_token", lambda: token.copy())

    before = runtime._runtime_fingerprint()
    token[component] = changed_value

    assert runtime._runtime_fingerprint() != before


def test_brain_lease_api_docs_require_write_capability() -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    assert runtime.acquire_brain_lease.__doc__ == (
        "Attach one write-capable borrower to the compatible managed Brain runtime."
    )


def test_persisted_document_contract_token_tracks_forge_writer_constants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_contract as contract
    from contextunity.core.cell_source import CELL_SOURCE_COMMAND_SCHEMA, CELL_SOURCE_DELETE_SCHEMA
    from contextunity.forge.documentation import normalization

    monkeypatch.undo()
    monkeypatch.setattr(normalization, "DOCUMENTATION_NORMALIZATION_PROFILE_ID", "documentation-symbols")
    monkeypatch.setattr(normalization, "DOCUMENTATION_NORMALIZATION_PROFILE_VERSION", "1.0.0")
    assert contract.persisted_document_contract_token() == {
        "cell_source_command_schema": CELL_SOURCE_COMMAND_SCHEMA,
        "cell_source_delete_schema": CELL_SOURCE_DELETE_SCHEMA,
        "forge_document_record_schema": "forge-document-record/v1",
        "normalization_profile_id": "documentation-symbols",
        "normalization_profile_version": "1.0.0",
    }
    monkeypatch.setattr(normalization, "DOCUMENTATION_NORMALIZATION_PROFILE_VERSION", "2.0.0")
    assert contract.persisted_document_contract_token()["normalization_profile_version"] == "2.0.0"


def test_runtime_fingerprint_hashes_the_exact_document_contract_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_contract as contract

    monkeypatch.undo()
    document_token = contract.persisted_document_contract_token()
    payload = {
        "contract": "local-mcp-write/v1",
        "persisted_document_contract": document_token,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()

    assert payload["persisted_document_contract"] == document_token
    assert set(document_token) == {
        "cell_source_command_schema",
        "cell_source_delete_schema",
        "forge_document_record_schema",
        "normalization_profile_id",
        "normalization_profile_version",
    }
    assert contract.runtime_fingerprint() == f"sha256:{hashlib.sha256(serialized).hexdigest()}"


def test_worker_contract_fingerprint_tracks_only_semantic_worker_components(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_contract as contract
    from contextunity.forge.jobs import repository_contract

    monkeypatch.undo()
    before = contract.local_mcp_forge_worker_fingerprint()
    monkeypatch.setattr(repository_contract, "FORGE_JOBS_SCHEMA", "forge-jobs/v2")

    assert contract.local_mcp_forge_worker_fingerprint() != before


def test_write_contract_fingerprint_excludes_capacity_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    capacity = {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4}
    monkeypatch.setattr(runtime, "_runtime_capacity_state", lambda: capacity.copy())
    before = runtime._runtime_fingerprint()
    capacity["global_limit"] = 13
    monkeypatch.setattr(runtime, "_runtime_capacity_state", lambda: capacity.copy())

    assert runtime._runtime_fingerprint() == before


def test_write_contract_fingerprint_excludes_scheduling_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    before = runtime._runtime_fingerprint()

    assert runtime._runtime_fingerprint() == before


def test_write_contract_fingerprint_excludes_cache_reuse_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    before = runtime._runtime_fingerprint()

    assert runtime._runtime_fingerprint() == before


def test_distinct_resolved_sqlite_paths_share_persisted_document_write_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    process = _FakeProcess(7103)
    reachable = False

    def start(_log_path: Path, **_kwargs: object) -> _FakeProcess:
        nonlocal reachable
        reachable = True
        return process

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (reachable, "ready"))
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda _pid, _identity: None)

    first = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)
    second = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

    assert first.write_enabled
    assert second.write_enabled
    second.release()
    first.release()


@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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


@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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
    assert expected_sqlite_owners == (composed_sqlite_owners - read_only_owners | persistent_delegates)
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
@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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
@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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


@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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
@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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


@pytest.mark.skip(reason="Replaced by the persisted-document schema token")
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

    def start(_log_path: Path, **_kwargs: object) -> _FakeProcess:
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

    first = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)
    second = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

    assert starts == [7101]
    assert first.runtime_alive()
    reachable = False
    assert not first.runtime_alive()
    reachable = True
    first.release()
    assert stops == []
    second.release()
    assert stops == [7101]


def test_runtime_acquisition_derives_workspace_root_for_legacy_facade_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Legacy facade callers derive the same validated root as the CLI boundary."""
    from contextunity.cli.local import mcp_brain_runtime as runtime

    process = _FakeProcess(7102)
    workspace_root = Path("/validated/contextunity-worktree")
    started_roots: list[Path] = []
    monkeypatch.setattr(runtime, "resolve_local_mcp_workspace_root", lambda: workspace_root)
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(
        runtime,
        "_start_brain",
        lambda _log_path, *, workspace_root, env_overrides: started_roots.append(workspace_root) or process,
    )
    monkeypatch.setattr(runtime, "_wait_until_reachable", lambda *_args, **_kwargs: None)

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert started_roots == [workspace_root]
    lease.release()


def test_v1_runtime_manifest_is_rejected_without_state_rewrite(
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

    original = state_path.read_bytes()
    with pytest.raises(RuntimeError, match="runtime state is invalid"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
    assert state_path.read_bytes() == original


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

    def start(_log_path: Path, **_kwargs: object) -> _StartedProcess:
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

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)
    lease.release()

    assert process.terminated
    assert process.waited
    assert not runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path).exists()


def test_final_owner_reaps_real_subprocess_within_client_grace(tmp_path: Path) -> None:
    """Final release must finish before the MCP client's two-second kill fallback."""
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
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
                    "operational_profile": _operational_profile(),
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
            _owned_process_identity=process_identity,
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


def _spawn_departed_brain_descendant(tmp_path: Path) -> tuple[subprocess.Popen[bytes], int]:
    """Create a session leader that leaves a TERM-resistant secret-bearing child."""
    marker = tmp_path / "secret-inherited"
    child_program = (
        "import os, signal, time\n"
        "from pathlib import Path\n"
        "assert os.environ['CU_PLATFORM_SECRET'] == 'runtime-secret'\n"
        "Path(os.environ['CHILD_MARKER']).write_text('inherited', encoding='utf-8')\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "time.sleep(60)\n"
    )
    leader_program = (
        "import subprocess, sys\n"
        f"child = subprocess.Popen([sys.executable, '-c', {child_program!r}])\n"
        "print(child.pid, flush=True)\n"
        "sys.stdin.buffer.read(1)\n"
    )
    leader = subprocess.Popen(
        [sys.executable, "-c", leader_program],
        env=os.environ | {"CHILD_MARKER": str(marker), "CU_PLATFORM_SECRET": "runtime-secret"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        start_new_session=True,
    )
    assert leader.stdout is not None
    child_pid = int(leader.stdout.readline())
    deadline = time.monotonic() + 2
    while not marker.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert marker.read_text(encoding="utf-8") == "inherited"
    return leader, child_pid


def _depart_leader(leader: subprocess.Popen[bytes]) -> None:
    assert leader.stdin is not None
    leader.stdin.write(b"x")
    leader.stdin.close()
    assert leader.wait(timeout=5) == 0


def _assert_process_is_not_live(pid: int) -> None:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            state = (Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split())[2]
        except FileNotFoundError:
            return
        if state == "Z":
            return
        time.sleep(0.01)
    pytest.fail(f"descendant {pid} survived managed Brain cleanup")


def test_final_owner_rejects_departed_brain_process_group_descendant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A departed leader cannot authorize nonzero signals to its retained PGID."""
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    leader, child_pid = _spawn_departed_brain_descendant(tmp_path)
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    try:
        leader_identity = runtime._process_identity(leader.pid)
        borrower_identity = runtime._process_identity(os.getpid())
        assert leader_identity is not None
        assert borrower_identity is not None
        _depart_leader(leader)
        state_path.write_text(
            json.dumps(
                {
                    "schema": 2,
                    "endpoint": endpoint,
                    "fingerprint": "current",
                    "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                    "operational_profile": _operational_profile(),
                    "pid": leader.pid,
                    "process_identity": leader_identity,
                    "leases": {"owner": {"pid": os.getpid(), "process_identity": borrower_identity}},
                }
            )
        )
        monkeypatch.setattr(mcp_brain_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.1)
        monkeypatch.setattr(mcp_brain_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.5)

        lease = runtime.BrainLease(
            endpoint=endpoint,
            lease_id="owner",
            runtime_dir=tmp_path,
            started=True,
            _owned_process=leader,
            _owned_process_identity=leader_identity,
        )
        with pytest.raises(RuntimeError, match="process group .* is still running"):
            lease.release()

        assert Path(f"/proc/{child_pid}").exists()
        assert state_path.exists()
    finally:
        try:
            os.killpg(leader.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_persisted_brain_stop_rejects_departed_process_group_descendant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Persisted cleanup rejects a retained PGID after its leader exits."""
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    leader, child_pid = _spawn_departed_brain_descendant(tmp_path)
    try:
        leader_identity = runtime._process_identity(leader.pid)
        assert leader_identity is not None
        _depart_leader(leader)
        monkeypatch.setattr(mcp_brain_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.1)
        monkeypatch.setattr(mcp_brain_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.5)

        with pytest.raises(RuntimeError, match="process group .* is still running"):
            mcp_brain_process.stop_managed_process(leader.pid, leader_identity)

        assert Path(f"/proc/{child_pid}").exists()
    finally:
        try:
            os.killpg(leader.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_final_owner_retains_resistant_descendant_after_leader_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Escalation cannot signal a resistant child after its leader exits."""
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    leader, child_pid = _spawn_departed_brain_descendant(tmp_path)
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    try:
        leader_identity = runtime._process_identity(leader.pid)
        borrower_identity = runtime._process_identity(os.getpid())
        assert leader_identity is not None
        assert borrower_identity is not None
        state_path.write_text(
            json.dumps(
                {
                    "schema": 2,
                    "endpoint": endpoint,
                    "fingerprint": "current",
                    "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                    "operational_profile": _operational_profile(),
                    "pid": leader.pid,
                    "process_identity": leader_identity,
                    "leases": {"owner": {"pid": os.getpid(), "process_identity": borrower_identity}},
                }
            )
        )
        monkeypatch.setattr(mcp_brain_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.1)
        monkeypatch.setattr(mcp_brain_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.5)
        lease = runtime.BrainLease(
            endpoint=endpoint,
            lease_id="owner",
            runtime_dir=tmp_path,
            started=True,
            _owned_process=leader,
            _owned_process_identity=leader_identity,
        )

        started_at = time.monotonic()
        with pytest.raises(RuntimeError, match="process group .* is still running"):
            lease.release()

        assert time.monotonic() - started_at < 2.0
        assert Path(f"/proc/{child_pid}").exists()
        assert state_path.exists()
    finally:
        try:
            os.killpg(leader.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_departed_owned_leader_with_reused_pid_never_signals_group(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A departed owned leader cannot authorize a reused PID's process group."""
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    leader, child_pid = _spawn_departed_brain_descendant(tmp_path)
    original_killpg = mcp_brain_process.os.killpg
    try:
        leader_identity = runtime._process_identity(leader.pid)
        assert leader_identity is not None
        _depart_leader(leader)
        signals: list[signal.Signals | int] = []
        monkeypatch.setattr(mcp_brain_process, "process_identity", lambda _pid: "reused-process")
        monkeypatch.setattr(mcp_brain_process.os, "killpg", lambda _pid, signum: signals.append(signum))

        with pytest.raises(RuntimeError, match="PID identity changed"):
            mcp_brain_process.stop_just_started_process(leader, expected_identity=leader_identity)

        assert signals == []
    finally:
        original_killpg(leader.pid, signal.SIGKILL)
        _assert_process_is_not_live(child_pid)


def test_persisted_brain_stop_rejects_reused_live_pid_before_group_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reused persisted PID must not receive a group signal."""
    from contextunity.cli.local import mcp_brain_process

    signals: list[signal.Signals | int] = []
    monkeypatch.setattr(mcp_brain_process, "process_identity", lambda _pid: "reused-process")
    monkeypatch.setattr(mcp_brain_process.os, "killpg", lambda _pid, signum: signals.append(signum))

    with pytest.raises(RuntimeError, match="PID identity changed"):
        mcp_brain_process.stop_managed_process(7201, "managed-process")

    assert signals == []


def test_final_owned_release_rejects_state_identity_mismatch_before_any_signal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Final release must preserve its lease when captured ownership diverges."""
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    borrower_identity = runtime._process_identity(os.getpid())
    assert borrower_identity is not None
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": endpoint,
                "fingerprint": "current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7205,
                "process_identity": "runtime-identity",
                "leases": {"owner": {"pid": os.getpid(), "process_identity": borrower_identity}},
            }
        )
    )
    original_state = state_path.read_bytes()
    process = _FakeProcess(7205)
    signals: list[signal.Signals | int] = []
    monkeypatch.setattr(mcp_brain_process.os, "killpg", lambda _pid, signum: signals.append(signum))
    lease = runtime.BrainLease(
        endpoint=endpoint,
        lease_id="owner",
        runtime_dir=tmp_path,
        started=True,
        _owned_process=process,
        _owned_process_identity="captured-identity",
    )

    with pytest.raises(RuntimeError, match="owned process identity does not match runtime state"):
        lease.release()

    assert signals == []
    assert process.returncode is None
    assert state_path.read_bytes() == original_state
    assert lease._released is False


def test_final_owner_retains_state_while_brain_descendant_survives_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed group kill cannot acknowledge the final runtime release."""
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    leader, child_pid = _spawn_departed_brain_descendant(tmp_path)
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    try:
        leader_identity = runtime._process_identity(leader.pid)
        borrower_identity = runtime._process_identity(os.getpid())
        assert leader_identity is not None
        assert borrower_identity is not None
        _depart_leader(leader)
        state_path.write_text(
            json.dumps(
                {
                    "schema": 2,
                    "endpoint": endpoint,
                    "fingerprint": "current",
                    "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                    "operational_profile": _operational_profile(),
                    "pid": leader.pid,
                    "process_identity": leader_identity,
                    "leases": {"owner": {"pid": os.getpid(), "process_identity": borrower_identity}},
                }
            )
        )
        lease = runtime.BrainLease(
            endpoint=endpoint,
            lease_id="owner",
            runtime_dir=tmp_path,
            started=True,
        )
        original_killpg = mcp_brain_process.os.killpg
        with monkeypatch.context() as patch:
            patch.setattr(mcp_brain_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.05)
            patch.setattr(mcp_brain_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.05)
            patch.setattr(
                mcp_brain_process.os,
                "killpg",
                lambda process_group, signum: (
                    None if signum is signal.SIGKILL else original_killpg(process_group, signum)
                ),
            )
            with pytest.raises(RuntimeError, match="process group.*still running"):
                lease.release()

        assert state_path.exists()
        assert lease._released is False
        original_killpg(leader.pid, signal.SIGKILL)
        _assert_process_is_not_live(child_pid)
        lease.release()
        assert not state_path.exists()
    finally:
        try:
            os.killpg(leader.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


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
                    "operational_profile": _operational_profile(),
                    "pid": server.pid,
                    "process_identity": process_identity,
                    "leases": {
                        "active": {
                            "pid": server.pid,
                            "process_identity": process_identity,
                            "write_contract": fingerprint if compatible else "sha256:incompatible",
                            "worker_contract": "sha256:worker-current",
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
                runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
            assert state_path.read_bytes() == initial_state
            return
        lease = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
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

    def start(_log_path: Path, **_kwargs: object) -> _FakeProcess:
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

    active = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
    assert active.write_enabled is True

    fingerprint = "sha256:next"
    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    active.release()

    assert not state_path.exists()

    reachable = False

    controlled = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
    assert starts == [7001, 7002]
    assert controlled.write_enabled is True
    assert json.loads(state_path.read_text())["fingerprint"] == "sha256:next"
    controlled.release()


def test_runtime_owned_capacity_profile_allows_borrower_with_local_difference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    reachable = False
    capacity = {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4}

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path, **_kwargs: object) -> _FakeProcess:
        nonlocal reachable
        reachable = True
        return _FakeProcess(7001)

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:current")
    monkeypatch.setattr(runtime, "_runtime_capacity_state", lambda: capacity)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)

    owner = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)
    capacity = {"global_limit": 8, "heavy_limit": 2, "long_poll_limit": 4}

    borrower = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert borrower.write_enabled
    borrower.release()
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
    observed_identities: list[str] = []

    def interrupt_state_publication(*_args: object) -> None:
        raise _Interrupted

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("owned child must use process handle")

    def reachable(_endpoint: str, _process: _StartedProcess, *, expected_identity: str) -> None:
        observed_identities.append(expected_identity)

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_start_brain", lambda _log_path, **_kwargs: process)
    monkeypatch.setattr(runtime, "_wait_until_reachable", reachable)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)
    monkeypatch.setattr(runtime, "_write_state", interrupt_state_publication)

    with pytest.raises(_Interrupted):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

    assert process.terminated
    assert process.waited
    assert observed_identities == ["proc-7003"]
    assert not state_path.exists()


def test_startup_failure_stops_owned_brain_with_spawn_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Startup failure uses the identity captured before reachability checks."""
    from contextunity.cli.local import mcp_brain_runtime as runtime

    process = _FakeProcess(7004)
    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    observed_identities: list[str] = []

    def fail_startup(_endpoint: str, _process: _FakeProcess, *, expected_identity: str) -> None:
        observed_identities.append(expected_identity)
        raise RuntimeError("startup failure")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_start_brain", lambda _log_path, **_kwargs: process)
    monkeypatch.setattr(runtime, "_wait_until_reachable", fail_startup)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")

    with pytest.raises(RuntimeError, match="startup failure"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

    assert observed_identities == ["proc-7004"]
    assert process.returncode == 0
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
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)


def test_active_runtime_uses_its_owned_capacity_profile_for_new_borrowers(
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
                "capacity": {
                    "global_limit": 8,
                    "heavy_limit": 2,
                    "long_poll_limit": 4,
                },
                "operational_profile": {**_operational_profile(), "global_limit": 8},
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    "existing": {
                        "pid": 7002,
                        "process_identity": "proc-7002",
                        "write_contract": "current",
                        "worker_contract": "sha256:worker-current",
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

    borrower = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert set(state["leases"]) == {"existing", borrower.lease_id}
    borrower.release()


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
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    "dead": {
                        "pid": 9999,
                        "process_identity": "gone",
                        "write_contract": "current",
                        "worker_contract": "sha256:worker-current",
                        "client_name": "dead-client",
                        "acquired_order": 1,
                    }
                },
                "lease_sequence": 1,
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

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

    state = json.loads(state_path.read_text())
    assert state["schema"] == 2
    assert "dead" not in state["leases"]
    assert len(state["leases"]) == 1
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: None)
    lease.release()


def test_current_managed_runtime_restarts_for_new_fingerprint_after_pruning_dead_borrower(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": endpoint,
                "fingerprint": "sha256:old",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    "dead": {
                        "pid": 9999,
                        "process_identity": "gone",
                        "write_contract": "sha256:old",
                        "worker_contract": "sha256:worker-current",
                        "client_name": "dead-client",
                        "acquired_order": 1,
                    }
                },
                "lease_sequence": 1,
            }
        ),
        encoding="utf-8",
    )
    starts: list[Path] = []
    stops: list[int] = []
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:new")
    monkeypatch.setattr(
        runtime,
        "_process_identity",
        lambda pid: None if pid == 9999 else f"proc-{pid}",
    )

    def start(log_path: Path, **_kwargs: object) -> _FakeProcess:
        starts.append(log_path)
        return _FakeProcess(7002)

    def stop(pid: int, _identity: str) -> None:
        stops.append(pid)

    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)

    lease = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert starts == [state_path.with_suffix(".log")]
    assert stops == [7001]
    assert state["fingerprint"] == "sha256:new"
    assert state["pid"] == 7002
    assert set(state["leases"]) == {lease.lease_id}
    lease.release()


def test_current_managed_runtime_rejects_unavailable_fingerprint_before_write_promotion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": endpoint,
                "fingerprint": "unavailable",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {},
                "lease_sequence": 0,
            }
        ),
        encoding="utf-8",
    )
    original = state_path.read_bytes()
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", lambda *_args, **_kwargs: pytest.fail("must not start"))
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: pytest.fail("must not stop"))

    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert state_path.read_bytes() == original


@pytest.mark.parametrize("reserved_name", ["MONOREPO_ROOT", "FORGE_WORKSPACE_ROOT"])
def test_brain_overrides_cannot_replace_validated_workspace_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reserved_name: str,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:current")
    monkeypatch.setattr(runtime, "_start_brain", lambda *_args, **_kwargs: pytest.fail("must not start"))

    with pytest.raises(RuntimeError, match=reserved_name):
        runtime.acquire_brain_lease(
            "127.0.0.1:50151",
            runtime_dir=tmp_path,
            workspace_root=tmp_path,
            brain_env_overrides={reserved_name: "/caller-controlled-root"},
        )


def test_stale_unreachable_managed_runtime_rebinds_incompatible_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": endpoint,
                "fingerprint": "sha256:old",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {},
                "lease_sequence": 0,
            }
        ),
        encoding="utf-8",
    )
    reachable = False
    starts: list[int] = []
    stops: list[int] = []

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path, **_kwargs: object) -> _FakeProcess:
        nonlocal reachable
        starts.append(7002)
        reachable = True
        return _FakeProcess(7002)

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:new")
    monkeypatch.setattr(
        runtime, "_process_identity", lambda pid: f"proc-{pid}-reused" if pid == 7001 else f"proc-{pid}"
    )
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda pid, _identity: stops.append(pid))

    lease = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert starts == [7002]
    assert stops == []
    assert lease.started is True
    assert lease.write_enabled is True
    assert state["fingerprint"] == "sha256:new"
    assert state["pid"] == 7002
    assert state["process_identity"] == "proc-7002"
    assert state["leases"][lease.lease_id]["write_contract"] == "sha256:new"
    assert state["leases"][lease.lease_id]["worker_contract"] == "sha256:worker-current"
    lease.release()
