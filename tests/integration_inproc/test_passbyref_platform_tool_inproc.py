"""In-process PassByRef proof: real PlatformToolRegistry dispatch (real
``make_platform_node``) -> real BrainClient -> real in-process ContextBrain
gRPC, with the ``CU_ENABLE_PASSBYREF`` feature flag turned on. No mocks.

Milestone 09 (PassByRef, DLQ-0, and provenance baselines, CP-1b): proves the
validation-matrix rows from phase-01 §10 #9 through the actual dispatch layer
platform tools use in production — not just the ``passbyref`` module in
isolation (that's covered by ``packages/core/tests/test_passbyref.py``) and
not just the middleware's no-op branches (covered by
``services/router/tests/unit/cortex/test_passbyref_middleware.py``).
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken
from contextunity.core.passbyref import (
    DEFAULT_PASSBYREF_THRESHOLD_BYTES,
    is_pass_by_ref,
    resolve_pass_by_ref,
)

pytestmark = pytest.mark.inproc


def _write_node_spec(scope_path: str) -> dict:
    return {
        "name": "write_large",
        "tool_binding": "platform:brain_blackboard_write",
        "tool_name": "brain_blackboard_write",
        "tool_kind": "platform",
        "config": {"tool_config": {"scope_path": scope_path}},
        "meta": {"handler": "brain_blackboard_write", "source": "platform_registry"},
    }


def _read_node_spec(ids: list[str]) -> dict:
    return {
        "name": "read_large",
        "tool_binding": "platform:brain_blackboard_read",
        "tool_name": "brain_blackboard_read",
        "tool_kind": "platform",
        "config": {"tool_config": {"ids": ids}},
        "meta": {"handler": "brain_blackboard_read", "source": "platform_registry"},
    }


@pytest.mark.asyncio
async def test_large_platform_tool_result_becomes_ref_when_enabled(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    monkeypatch.setattr(get_core_config(), "enable_passbyref", True)

    # Write 10 sizeable blackboard records, then batch-read all of them —
    # the read RPC's own {records: [...]} response easily exceeds the
    # threshold, which is exactly the scenario PassByRef targets: a large
    # tool result that would otherwise be copied at every graph hop.
    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }
    ids: list[str] = []
    for i in range(10):
        state["final_output"] = {"data": "z" * 200}
        write_node = make_platform_node(_write_node_spec(f"tenantA.passbyref.step{i}"), {})
        written = await write_node(state, {})
        ids.append(str(written["final_output"]["id"]))

    read_node = make_platform_node(_read_node_spec(ids), {})
    read_update = await read_node(state, {})
    final_output = read_update["final_output"]

    assert is_pass_by_ref(final_output), (
        f"Expected a PassByRef envelope for a >{DEFAULT_PASSBYREF_THRESHOLD_BYTES}-byte result, got: {final_output!r}"
    )
    assert final_output["origin_tenant_id"] == "tenant-a"

    # Round trip: resolving the envelope must recover the original records.
    from contextunity.core.sdk import BrainClient
    from contextunity.core.sdk.contextunit import ContextUnit

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    resolved_unit = await resolve_pass_by_ref(
        ContextUnit(payload=final_output), tenant_id="tenant-a", brain_client=client
    )
    resolved_records = resolved_unit.payload["records"]
    assert isinstance(resolved_records, list)
    assert len(resolved_records) == 10
    await client.channel.close()


@pytest.mark.asyncio
async def test_large_platform_tool_result_stays_inline_when_disabled(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    """Same scenario as above, flag left off — proves the default posture
    (feature flag off) is unchanged from before PassByRef existed."""
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    monkeypatch.setattr(get_core_config(), "enable_passbyref", False)

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }
    ids: list[str] = []
    for i in range(10):
        state["final_output"] = {"data": "z" * 200}
        write_node = make_platform_node(_write_node_spec(f"tenantA.passbyref.disabled.step{i}"), {})
        written = await write_node(state, {})
        ids.append(str(written["final_output"]["id"]))

    read_node = make_platform_node(_read_node_spec(ids), {})
    read_update = await read_node(state, {})
    final_output = read_update["final_output"]

    assert not is_pass_by_ref(final_output)
    assert isinstance(final_output["records"], list)
    assert len(final_output["records"]) == 10
