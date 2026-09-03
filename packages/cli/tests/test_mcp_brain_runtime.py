"""Public local MCP Brain runtime contracts."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_state_manifest_admission_and_inspection_are_endpoint_scoped(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    endpoint = "127.0.0.1:50151"
    lease = mcp_brain_contract.LeaseRecord(
        pid=4321,
        process_identity="borrower-identity",
        client_name="test-client",
        write_contract="sha256:current",
        worker_contract="sha256:worker",
        acquired_order=1,
    )
    state = mcp_brain_contract.RuntimeState(
        schema=mcp_brain_contract.STATE_SCHEMA,
        endpoint=endpoint,
        fingerprint="sha256:current",
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=1234,
        process_identity="runtime-identity",
        leases={"borrower": lease},
        lease_sequence=0,
        operational_profile={
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )
    state_path = mcp_brain_state.runtime_state_path(endpoint, runtime_dir=tmp_path)
    missing = mcp_brain_state.inspect_brain_runtime(endpoint, runtime_dir=tmp_path)

    assert missing["validation"] == "missing"
    assert missing["manifest_path"] == str(state_path)

    assert (
        mcp_brain_state.preflight_lease_admission(
            state,
            lease_id="next",
            lease=lease,
            fingerprint="sha256:current",
        )
        == 1
    )

    mcp_brain_state.write_state(state_path, state)

    assert state_path.exists()


def test_contract_fingerprint_and_runtime_environment_are_stable(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    endpoint = "127.0.0.1:50151"
    fingerprint = mcp_brain_contract.runtime_fingerprint()
    state = mcp_brain_contract.RuntimeState(
        schema=mcp_brain_contract.STATE_SCHEMA,
        endpoint=endpoint,
        fingerprint=fingerprint,
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=1234,
        process_identity="runtime-identity",
        leases={},
        lease_sequence=0,
        operational_profile={
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )
    mcp_brain_state.write_state(mcp_brain_state.runtime_state_path(endpoint, runtime_dir=tmp_path), state)
    environment = mcp_brain_state.runtime_operational_env(endpoint, runtime_dir=tmp_path)

    assert fingerprint.startswith("sha256:")
    assert len(fingerprint) == len("sha256:") + 64
    assert environment == {
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
        "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "0",
    }


def test_lease_admission_rejects_capacity_before_state_mutation() -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    endpoint = "127.0.0.1:50151"
    lease = mcp_brain_contract.LeaseRecord(
        pid=10_000,
        process_identity="identity",
        client_name="test-client",
        write_contract="sha256:current",
        worker_contract="sha256:worker",
        acquired_order=1,
    )
    leases = {str(index): lease for index in range(4_096)}
    state = mcp_brain_contract.RuntimeState(
        schema=mcp_brain_contract.STATE_SCHEMA,
        endpoint=endpoint,
        fingerprint="sha256:current",
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=1234,
        process_identity="runtime-identity",
        leases=leases,
        lease_sequence=0,
        operational_profile={
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )

    with pytest.raises(RuntimeError, match="lease limit has been reached"):
        mcp_brain_state.preflight_lease_admission(
            state,
            lease_id="next",
            lease=lease,
            fingerprint="sha256:replacement",
        )

    assert len(state["leases"]) == len(leases)


def test_existing_runtime_join_restores_prior_state_after_directory_sync_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import (
        mcp_brain_contract,
        mcp_brain_process,
        mcp_brain_runtime,
        mcp_brain_runtime_files,
        mcp_brain_state,
    )

    endpoint = "127.0.0.1:50151"
    fingerprint = "sha256:current"
    state_path = mcp_brain_state.runtime_state_path(endpoint, runtime_dir=tmp_path)
    prior_state = mcp_brain_contract.RuntimeState(
        schema=2,
        endpoint=endpoint,
        fingerprint=fingerprint,
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=7201,
        process_identity="proc-7201",
        leases={
            "prior": {
                "pid": 7202,
                "process_identity": "proc-7202",
                "client_name": "prior-client",
                "write_contract": fingerprint,
                "worker_contract": "sha256:worker",
                "acquired_order": 1,
            }
        },
        lease_sequence=1,
        operational_profile={
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )
    mcp_brain_state.write_state(state_path, prior_state)
    stopped: list[tuple[int, str]] = []
    original_fsync = mcp_brain_runtime_files.RuntimeDirectory.fsync
    failed = False

    def process_identity(pid: int) -> str:
        return f"proc-{pid}"

    def endpoint_reachable(_endpoint: str) -> tuple[bool, str]:
        return True, "ready"

    def fsync(directory: mcp_brain_runtime_files.RuntimeDirectory) -> None:
        nonlocal failed
        if not failed:
            failed = True
            raise OSError("injected directory sync failure")
        original_fsync(directory)

    def stop_managed_process(pid: int, identity: str) -> None:
        stopped.append((pid, identity))

    def process_name(_pid: int) -> str:
        return "joining-client"

    monkeypatch.setattr(mcp_brain_contract, "runtime_fingerprint", lambda: fingerprint)
    monkeypatch.setattr(mcp_brain_contract, "local_mcp_forge_worker_fingerprint", lambda: "sha256:worker")
    monkeypatch.setattr(mcp_brain_state, "process_identity", process_identity)
    monkeypatch.setattr(mcp_brain_state, "process_name", process_name)
    monkeypatch.setattr(mcp_brain_state, "runtime_capacity_state", lambda: prior_state["capacity"])
    monkeypatch.setattr(mcp_brain_state, "runtime_operational_profile", lambda: prior_state["operational_profile"])
    monkeypatch.setattr(mcp_brain_runtime, "check_endpoint_reachable", endpoint_reachable)
    monkeypatch.setattr(mcp_brain_process, "stop_managed_process", stop_managed_process)
    monkeypatch.setattr(mcp_brain_runtime_files.RuntimeDirectory, "fsync", fsync)

    with pytest.raises(mcp_brain_state.PublishedStateSyncError):
        mcp_brain_runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert mcp_brain_state.read_state(state_path) == prior_state
    assert stopped == []
