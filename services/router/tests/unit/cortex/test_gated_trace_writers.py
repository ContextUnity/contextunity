"""Runtime parity tests for gate-off trace writers during Stage B cut-over."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken
from contextunity.core.types import JsonDict
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.compiler.platform_tools import reflect
from contextunity.router.cortex.dispatcher_agent.nodes import trace as dispatcher_trace
from contextunity.router.cortex.types import GraphState
from contextunity.router.service.mixins.execution import runtime_evidence_setup


class _NoopMemoryManager:
    def __init__(self, config: object, *, tenant_id: str) -> None:
        _ = config, tenant_id


def _state() -> GraphState:
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant-1",
        "session_id": "session-1",
        "platform": "test",
        "access_token": ContextToken(
            token_id="token-1",
            allowed_tenants=("tenant-1",),
        ),
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": "trace-1",
        "_start_ts": 1.0,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
    }


def _tenant_from_state(state: GraphState, *, binding: str = "") -> str:
    _ = state, binding
    return "tenant-1"


def _missing_tool(name: str) -> None:
    pytest.fail(f"graph node resolved terminal tool {name}")


def _patch_shared_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reflect, "get_core_config", lambda: object())
    monkeypatch.setattr(reflect, "MemoryManager", _NoopMemoryManager)
    monkeypatch.setattr(
        reflect,
        "resolve_tenant_from_state",
        _tenant_from_state,
    )


@pytest.mark.parametrize("owner", ["dispatcher", "router_reflect"])
@pytest.mark.asyncio
async def test_active_recorder_skips_gate_off_trace_writer(
    monkeypatch: pytest.MonkeyPatch,
    owner: str,
) -> None:
    """Gate-on returns before resolving or invoking the gate-off trace tool."""
    _patch_shared_dependencies(monkeypatch)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_run_recorder", object)

    from contextunity.router.modules import tools

    def fail_get_tool(name: str) -> None:
        raise AssertionError(f"active recorder reached gate-off tool {name}")

    monkeypatch.setattr(tools, "get_tool", fail_get_tool)

    if owner == "dispatcher":
        result = await dispatcher_trace.reflect_dispatcher(_state(), RunnableConfig())
    else:
        result = await reflect.reflect_interaction(_state())

    assert result == {}


@pytest.mark.parametrize("owner", ["dispatcher", "router_reflect"])
@pytest.mark.asyncio
async def test_graph_nodes_never_own_gate_off_trace_write(
    monkeypatch: pytest.MonkeyPatch,
    owner: str,
) -> None:
    """Gate-off persistence remains exclusive to secured execution finalization."""
    _patch_shared_dependencies(monkeypatch)
    monkeypatch.setattr(runtime_evidence_setup, "get_active_run_recorder", lambda: None)

    from contextunity.router import langchain_boundaries
    from contextunity.router.modules import tools

    payloads: list[JsonDict] = []
    monkeypatch.setattr(
        tools,
        "get_tool",
        _missing_tool,
    )

    async def record_invoke(tool: object, payload: JsonDict) -> JsonDict:
        payloads.append(payload)
        return {"success": True}

    monkeypatch.setattr(langchain_boundaries, "invoke_tool_arun", record_invoke)

    if owner == "dispatcher":
        result = await dispatcher_trace.reflect_dispatcher(_state(), RunnableConfig())
    else:
        result = await reflect.reflect_interaction(_state())

    assert result == {}
    assert payloads == []


pytestmark = pytest.mark.ordinary
