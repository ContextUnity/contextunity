"""In-process PassByRef: make_platform_node → BrainClient → in-process Brain gRPC."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken
from contextunity.core.passbyref import (
    DEFAULT_PASSBYREF_THRESHOLD_BYTES,
    is_pass_by_ref,
    resolve_pass_by_ref,
)
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.payload import get_object_list
from contextunity.core.types import ContextUnitPayload, is_json_dict
from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.types import GraphState

pytestmark = pytest.mark.inproc


def _write_node_spec(scope_path: str) -> CompilerNodeSpec:
    return {
        "name": "write_large",
        "tool_binding": "platform:brain_blackboard_write",
        "tool_name": "brain_blackboard_write",
        "tool_kind": "platform",
        "config": {"tool_config": {"scope_path": scope_path}},
        "meta": {"source": "platform_registry"},
    }


def _read_node_spec(ids: list[str]) -> CompilerNodeSpec:
    return {
        "name": "read_large",
        "tool_binding": "platform:brain_blackboard_read",
        "tool_name": "brain_blackboard_read",
        "tool_kind": "platform",
        "config": {"tool_config": {"ids": ids}},
        "meta": {"source": "platform_registry"},
    }


def _graph_state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {"project_id": "test_project"},
        "tenant_id": "tenant-a",
        "session_id": "session-1",
        "platform": "inproc",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
        "__token__": token,
    }


async def _batch_read_output(
    *,
    scope_prefix: str,
    token: ContextToken,
) -> ContextUnitPayload:
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    state = _graph_state(token)
    ids: list[str] = []
    for i in range(10):
        state["final_output"] = {"data": "z" * 200}
        written = await make_platform_node(_write_node_spec(f"{scope_prefix}.step{i}"), {})(state, {})
        written_out = written["final_output"]
        if not is_json_dict(written_out):
            raise AssertionError("blackboard write must return a JSON payload")
        ids.append(str(written_out["id"]))

    read_update = await make_platform_node(_read_node_spec(ids), {})(state, {})
    final_output = read_update["final_output"]
    if not is_json_dict(final_output):
        raise AssertionError(f"expected JSON tool result, got {type(final_output).__name__}")
    return dict(final_output)


@pytest.mark.asyncio
async def test_large_platform_tool_result_becomes_ref_when_enabled(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.config import get_core_config

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    monkeypatch.setattr(get_core_config(), "enable_passbyref", True)

    final_output = await _batch_read_output(
        scope_prefix="tenantA.passbyref",
        token=memory_token,
    )
    assert is_pass_by_ref(final_output), (
        f"Expected a PassByRef envelope for a >{DEFAULT_PASSBYREF_THRESHOLD_BYTES}-byte result, got: {final_output!r}"
    )
    assert final_output.get("origin_tenant_id") == "tenant-a"

    client = BrainClient(host=brain_grpc_addr, token=memory_token, tenant_id="tenant-a")
    try:
        resolved_unit = await resolve_pass_by_ref(
            ContextUnit(payload=final_output),
            tenant_id="tenant-a",
            brain_client=client,
        )
        resolved_records = get_object_list(resolved_unit.payload, "records")
        assert len(resolved_records) == 10
    finally:
        await client.channel.close()


@pytest.mark.asyncio
async def test_large_platform_tool_result_stays_inline_when_disabled(
    brain_grpc_addr: str,
    memory_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.config import get_core_config

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    monkeypatch.setattr(get_core_config(), "enable_passbyref", False)

    final_output = await _batch_read_output(
        scope_prefix="tenantA.passbyref.disabled",
        token=memory_token,
    )
    assert not is_pass_by_ref(final_output)
    records = get_object_list(final_output, "records")
    assert records.__len__() == 10
