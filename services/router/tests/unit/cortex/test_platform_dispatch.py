"""Composed platform-node dispatch contracts through the public registry."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.tokens import ContextToken
from pydantic import BaseModel

from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.platform_registry import platform_registry
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, coerce_compiler_node_spec
from contextunity.router.cortex.types import GraphState, StateUpdate, require_graph_state

_BINDING = "router_public_dispatch_contract"


class DispatchConfig(BaseModel):
    """Public schema used by the composed registry binding."""

    value: str


@dataclass
class DispatchBoundary:
    """Typed executor boundary for the public platform registry."""

    requests: list[DispatchConfig] = field(default_factory=list)

    async def execute(self, state: GraphState, config: BaseModel) -> StateUpdate:
        _ = state
        assert isinstance(config, DispatchConfig)
        self.requests.append(config)
        return {"id": config.value, "status": "written"}


_BOUNDARY = DispatchBoundary()


async def _initialize_registry() -> None:
    if platform_registry.has(_BINDING):
        return
    initializer = make_platform_node(
        coerce_compiler_node_spec(
            {
                "name": "initialize",
                "type": "tool",
                "tool_binding": "brain_blackboard_write",
                "config": {},
            }
        ),
        {},
    )
    with pytest.raises(PlatformServiceError, match="Context token missing"):
        # Missing state credentials force lazy production registration without calling a service.
        await initializer(require_graph_state({}), {})
    platform_registry.register(
        binding=_BINDING,
        executor=_BOUNDARY.execute,
        config_schema=DispatchConfig,
        required_scopes=["router:read"],
        effect_policy="read_only",
    )


def _state(*permissions: str) -> GraphState:
    return require_graph_state(
        {
            "tenant_id": "tenant-a",
            "messages": [],
            "dynamic": {},
            "metadata": {},
            "__token__": ContextToken(token_id="dispatch", permissions=permissions),
        }
    )


def _node(*, output_key: str = "final_output", value: str = "uuid-123") -> CompilerNodeSpec:
    return coerce_compiler_node_spec(
        {
            "name": "public_dispatch",
            "type": "tool",
            "tool_binding": _BINDING,
            "config": {"state_output_key": output_key, "tool_config": {"value": value}},
        }
    )


@pytest.mark.asyncio
async def test_registered_platform_node_returns_executor_result() -> None:
    await _initialize_registry()
    _BOUNDARY.requests.clear()

    result = await make_platform_node(_node(), {})(_state("router:read"), {})

    assert result["final_output"] == {"id": "uuid-123", "status": "written"}
    assert _BOUNDARY.requests == [DispatchConfig(value="uuid-123")]


@pytest.mark.asyncio
async def test_registered_platform_node_rejects_missing_scope() -> None:
    await _initialize_registry()
    _BOUNDARY.requests.clear()

    with pytest.raises(SecurityError, match="router:read"):
        await make_platform_node(_node(), {})(_state("brain:read"), {})

    assert _BOUNDARY.requests == []


@pytest.mark.asyncio
async def test_registered_platform_node_routes_configured_output() -> None:
    await _initialize_registry()
    _BOUNDARY.requests.clear()

    result = await make_platform_node(_node(output_key="search_results", value="doc-1"), {})(
        _state("router:read"), {}
    )

    assert result["search_results"] == {"id": "doc-1", "status": "written"}


pytestmark = pytest.mark.ordinary
