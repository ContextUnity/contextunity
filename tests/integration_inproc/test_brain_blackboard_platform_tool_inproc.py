"""In-process Router platform tools: make_platform_node → BrainClient → grpc.aio Brain."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.config import get_core_config
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.payload import get_dict, get_dict_list, get_str
from contextunity.core.types import JsonValue, is_object_dict
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.types.state import is_graph_state
from langchain_core.runnables import RunnableConfig

pytestmark = pytest.mark.inproc

_EMPTY_MANIFEST: ProjectManifest = {}
_EMPTY_CONFIG: RunnableConfig = {}
_EMPTY_CTX: dict[str, JsonValue] = {}


def _write_node_spec(scope_path: str) -> CompilerNodeSpec:
    return {
        "name": "write_intermediate",
        "tool_binding": "platform:brain_blackboard_write",
        "tool_name": "brain_blackboard_write",
        "tool_kind": "platform",
        "config": {"tool_config": {"scope_path": scope_path}},
        "meta": {"source": "platform_registry", "tool_kind": "platform"},
    }


def _read_node_spec(ids: list[str]) -> CompilerNodeSpec:
    return {
        "name": "read_intermediate",
        "tool_binding": "platform:brain_blackboard_read",
        "tool_name": "brain_blackboard_read",
        "tool_kind": "platform",
        "config": {"tool_config": {"ids": ids}},
        "meta": {"source": "platform_registry", "tool_kind": "platform"},
    }


def _tool_state(*, tenant_id: str, token: ContextToken) -> dict[str, object]:
    return {
        "tenant_id": tenant_id,
        "messages": [],
        "__token__": token,
        "metadata": {"project_id": "test_project"},
    }


@pytest.mark.asyncio
async def test_platform_tool_write_then_read_roundtrip(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    state = _tool_state(tenant_id="tenant-a", token=memory_token)
    assert is_graph_state(state)

    write_update = await make_platform_node(_write_node_spec("tenantA.platform.step1"), _EMPTY_MANIFEST)(
        state, _EMPTY_CONFIG
    )
    assert is_object_dict(write_update)
    written = get_dict(write_update, "final_output")
    record_id = get_str(written, "id")
    assert record_id
    assert get_str(written, "scope_path") == "tenantA.platform.step1"

    read_update = await make_platform_node(_read_node_spec([record_id]), _EMPTY_MANIFEST)(state, _EMPTY_CONFIG)
    assert is_object_dict(read_update)
    records = get_dict_list(get_dict(read_update, "final_output"), "records")
    assert len(records) == 1
    assert get_str(records[0], "id") == record_id


@pytest.mark.asyncio
async def test_platform_tool_rejects_wrong_scope_family(
    brain_grpc_addr: str, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    brain_only_token = token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("brain:write", "brain:read"),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )
    state = _tool_state(tenant_id="tenant-a", token=brain_only_token)
    assert is_graph_state(state)
    write_node = make_platform_node(_write_node_spec("tenantA.platform.denied"), _EMPTY_MANIFEST)
    with pytest.raises(SecurityError, match="memory:write"):
        await write_node(state, _EMPTY_CONFIG)
