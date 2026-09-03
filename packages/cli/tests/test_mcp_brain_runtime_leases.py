"""Lease persistence and restart-admission contracts for local MCP Brain."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_dead_borrowers_are_pruned_before_restart_admission() -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    lease = mcp_brain_contract.LeaseRecord(
        pid=999_999_999,
        process_identity="departed",
        client_name="departed-client",
        write_contract="sha256:old",
        worker_contract="sha256:worker",
        acquired_order=1,
    )
    state = mcp_brain_contract.RuntimeState(
        schema=mcp_brain_contract.STATE_SCHEMA,
        endpoint="127.0.0.1:50151",
        fingerprint="sha256:old",
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=999_999_998,
        process_identity="departed-runtime",
        leases={"departed": lease},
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

    assert mcp_brain_state.prune_dead_leases(state)
    assert state["leases"] == {}
    assert not mcp_brain_state.elect_active_write_contract(state)


def test_valid_runtime_profile_is_restart_compatible() -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    state = mcp_brain_contract.RuntimeState(
        schema=mcp_brain_contract.STATE_SCHEMA,
        endpoint="127.0.0.1:50151",
        fingerprint="sha256:current",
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

    mcp_brain_state.validate_operational_profile(state)


def test_acquire_rejects_unavailable_contract_before_runtime_side_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_runtime

    endpoint = "127.0.0.1:50151"
    monkeypatch.setattr(
        mcp_brain_contract,
        "runtime_fingerprint",
        lambda: mcp_brain_contract.WRITE_CONTRACT_UNAVAILABLE,
    )

    with pytest.raises(RuntimeError, match="persisted document contract is unavailable"):
        mcp_brain_runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert not mcp_brain_runtime.runtime_state_path(endpoint, runtime_dir=tmp_path).exists()
