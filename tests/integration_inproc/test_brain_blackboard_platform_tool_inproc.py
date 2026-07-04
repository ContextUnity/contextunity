"""In-process Router platform tool: real PlatformToolRegistry dispatch ->
real BrainClient -> real in-process ContextBrain gRPC. No mocks.

This is the layer milestone-05 targets specifically: milestone 04's
in-process test called ``BrainClient`` directly, bypassing the Router
platform-tool dispatch (scope check + config validation + tool_telemetry)
entirely. This test goes through ``make_platform_node()`` — the exact
factory the graph compiler uses — so a scope-family mismatch between the
Router's tool registration and Brain's own permission map (as found and
fixed here: ``brain_blackboard_write``/``read`` required ``brain:write``/
``brain:read`` while Brain's handler requires ``memory:write``/``memory:read``)
is caught instead of silently passing because the client was called directly.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken

pytestmark = pytest.mark.inproc


def _write_node_spec(scope_path: str) -> dict:
    return {
        "name": "write_intermediate",
        "tool_binding": "platform:brain_blackboard_write",
        "tool_name": "brain_blackboard_write",
        "tool_kind": "platform",
        "config": {"tool_config": {"scope_path": scope_path}},
        "meta": {"handler": "brain_blackboard_write", "source": "platform_registry"},
    }


def _read_node_spec(ids: list[str]) -> dict:
    return {
        "name": "read_intermediate",
        "tool_binding": "platform:brain_blackboard_read",
        "tool_name": "brain_blackboard_read",
        "tool_kind": "platform",
        "config": {"tool_config": {"ids": ids}},
        "meta": {"handler": "brain_blackboard_read", "source": "platform_registry"},
    }


@pytest.mark.asyncio
async def test_platform_tool_write_then_read_roundtrip(
    brain_grpc_addr: str, memory_token: ContextToken, monkeypatch: pytest.MonkeyPatch
):
    from contextunity.core.config import get_core_config
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    # get_core_config() is a cached singleton, already instantiated by the
    # autouse inproc_auth_env fixture before this test body runs — setting
    # CU_BRAIN_GRPC_URL via monkeypatch.setenv() here would have no effect
    # since the config won't re-read the environment. Patch the attribute
    # on the live singleton directly (same pattern inproc_auth_env itself
    # uses for shield_url).
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": memory_token,
        "metadata": {"project_id": "test_project"},
    }

    write_node = make_platform_node(_write_node_spec("tenantA.platform.step1"), {})
    write_update = await write_node(state, {})
    written = write_update.get("final_output")
    assert isinstance(written, dict)
    assert written.get("id")
    assert written.get("scope_path") == "tenantA.platform.step1"

    read_node = make_platform_node(_read_node_spec([str(written["id"])]), {})
    read_update = await read_node(state, {})
    read_result = read_update.get("final_output")
    assert isinstance(read_result, dict)
    records = read_result.get("records")
    assert isinstance(records, list)
    assert len(records) == 1
    assert records[0]["id"] == written["id"]


@pytest.mark.asyncio
async def test_platform_tool_rejects_wrong_scope_family(
    brain_grpc_addr: str, token_builder, monkeypatch: pytest.MonkeyPatch
):
    """A brain:write/brain:read-only token must NOT satisfy the Blackboard
    tools — they require memory:write/memory:read. This is the exact
    scope-family bug found during milestone 05: the Router registration
    previously required brain:write/brain:read, which would have made this
    assertion fail (i.e. wrongly authorized) before the fix.
    """
    from contextunity.core.config import get_core_config
    from contextunity.core.exceptions import SecurityError
    from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    brain_only_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:write", "brain:read"),
        allowed_tenants=("tenant-a",),
        ttl_s=3600.0,
    )
    state = {
        "tenant_id": "tenant-a",
        "messages": [],
        "__token__": brain_only_token,
        "metadata": {"project_id": "test_project"},
    }

    write_node = make_platform_node(_write_node_spec("tenantA.platform.denied"), {})
    with pytest.raises(SecurityError, match="memory:write"):
        await write_node(state, {})
