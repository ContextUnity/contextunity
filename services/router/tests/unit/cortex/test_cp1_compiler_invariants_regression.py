"""Compiler security, telemetry, and manifest compatibility regressions."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from operator import methodcaller
from typing import Protocol, TypeGuard, runtime_checkable

import pytest
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.manifest.models import ContextUnityProject
from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_object_dict
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from contextunity.router.core.exceptions import RouterGraphBuilderError
from contextunity.router.cortex.compiler.node_executors.telemetry import tool_telemetry
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    NodeMeta,
    ProjectManifest,
)
from contextunity.router.cortex.events import BrainEvent
from contextunity.router.cortex.types import GraphState


@runtime_checkable
class _CompiledGraph(Protocol):
    async def ainvoke(self, state: GraphState) -> object: ...


def _is_compiled_graph(value: object) -> TypeGuard[_CompiledGraph]:
    return isinstance(value, _CompiledGraph)


def _blackboard_nodes_and_edges() -> tuple[list[CompilerNodeSpec], list[CompilerEdgeSpec]]:
    """Return a typed Blackboard write/read topology."""
    nodes: list[CompilerNodeSpec] = [
        {
            "name": "write_intermediate",
            "type": "tool",
            "tool_binding": "platform:brain_blackboard_write",
            "config": {"tool_config": {"scope_path": "contextmed.phase1.run", "ttl_seconds": 900}},
        },
        {
            "name": "read_intermediate",
            "type": "tool",
            "tool_binding": "platform:brain_blackboard_read",
            "config": {"tool_config": {"ids": []}},
        },
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "write_intermediate"},
        {"from_node": "write_intermediate", "to_node": "read_intermediate"},
        {"from_node": "read_intermediate", "to_node": "__end__"},
    ]
    return nodes, edges


def _brain_manifest() -> ProjectManifest:
    return {"services": {"brain": {"enabled": True}}}


def _graph_state() -> GraphState:
    token = ContextToken(
        token_id="cp1-regression",
        user_id="test-user",
        allowed_tenants=("test_tenant",),
        permissions=("memory:read", "memory:write"),
    )
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": "test_tenant",
        "session_id": "test-session",
        "platform": "test",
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


async def _stream_tool_result_payloads(
    operation: Callable[[], Awaitable[object]],
    observed: list[dict[str, object]],
) -> object:
    """Observe tool telemetry through LangChain's public custom-event stream."""
    node_meta: NodeMeta = {"source": "platform_registry"}

    async def invoke(_: object) -> object:
        return await tool_telemetry(
            node_name="write_intermediate",
            tool_binding="platform:brain_blackboard_write",
            tool_kind="platform",
            node_meta=node_meta,
            state=_graph_state(),
            execute_fn=operation,
        )

    async for event in RunnableLambda(invoke).astream_events({}, version="v2"):
        if event["event"] != "on_custom_event" or event["name"] != "brain_event":
            continue
        data = event["data"]
        if not is_object_dict(data):
            continue
        brain_event = data.get("event")
        if isinstance(brain_event, BrainEvent) and is_object_dict(brain_event.data):
            observed.append(brain_event.data)
    return None


class TestBlackboardCompilerSecurity:
    """Compiled Blackboard graphs retain secure execution at their public seam."""

    @pytest.mark.asyncio
    @pytest.mark.ordinary
    async def test_compiled_blackboard_graph_rejects_execution_without_active_token(self) -> None:
        from contextunity.router.cortex.compiler.builder import build_local_graph

        nodes, edges = _blackboard_nodes_and_edges()
        compile_graph = methodcaller("compile")
        compiled_graph: object = compile_graph(build_local_graph(nodes, edges, _brain_manifest()))
        assert _is_compiled_graph(compiled_graph)

        with pytest.raises(SecurityError):
            await compiled_graph.ainvoke(_graph_state())

    @pytest.mark.ordinary
    def test_unknown_platform_binding_fails_closed(self) -> None:
        from contextunity.router.cortex.compiler.builder import build_local_graph

        nodes: list[CompilerNodeSpec] = [
            {"name": "bogus", "type": "tool", "tool_binding": "platform:does_not_exist"}
        ]
        edges: list[CompilerEdgeSpec] = [
            {"from_node": "__start__", "to_node": "bogus"},
            {"from_node": "bogus", "to_node": "__end__"},
        ]

        with pytest.raises(RouterGraphBuilderError):
            build_local_graph(nodes, edges, _brain_manifest())


class TestToolResultTelemetryShape:
    """LangChain's public event stream exposes stable tool telemetry envelopes."""

    @pytest.mark.asyncio
    @pytest.mark.ordinary
    async def test_success_payload_has_required_fields(self) -> None:
        observed: list[dict[str, object]] = []

        async def execute() -> dict[str, str]:
            return {"id": "bb-1"}

        result = await _stream_tool_result_payloads(execute, observed)

        assert result is None
        assert len(observed) == 1
        payload = observed[0]
        assert payload["status"] == "ok"
        assert isinstance(payload["duration_ms"], int)
        assert payload["tool_kind"] == "platform"
        assert payload["tool_binding"] == "platform:brain_blackboard_write"
        assert payload["error"] is None

    @pytest.mark.asyncio
    @pytest.mark.ordinary
    async def test_error_payload_has_stable_envelope(self) -> None:
        observed: list[dict[str, object]] = []

        async def execute() -> None:
            raise PlatformServiceError(message="Blackboard write failed")

        with pytest.raises(PlatformServiceError):
            await _stream_tool_result_payloads(execute, observed)

        assert len(observed) == 1
        payload = observed[0]
        error = payload["error"]
        assert is_object_dict(error)
        assert payload["status"] == "error"
        assert error == {
            "code": "platform_service_error",
            "message": "A platform service error occurred.",
            "retryable": False,
        }


class TestManifestApiVersionFailClosed:
    """The public manifest model accepts only the supported API version."""

    @pytest.mark.ordinary
    def test_v1alpha8_accepted(self) -> None:
        project = ContextUnityProject.model_validate(_manifest_data("contextunity/v1alpha8"))

        assert project.apiVersion == "contextunity/v1alpha8"

    @pytest.mark.parametrize(
        "bad_version",
        ["contextunity/v1alpha7", "contextunity/v1alpha6", "contextunity/v2", "bogus"],
    )
    @pytest.mark.ordinary
    def test_unknown_apiversion_fails_closed(self, bad_version: str) -> None:
        with pytest.raises(ValidationError):
            ContextUnityProject.model_validate(_manifest_data(bad_version))


def _manifest_data(api_version: str) -> dict[str, object]:
    return {
        "apiVersion": api_version,
        "kind": "ContextUnityProject",
        "project": {"id": "test", "name": "Test"},
        "services": {"router": {"enabled": True}},
        "router": {
            "graph": {"main": {"template": "yaml:retrieval_augmented"}},
            "config": {"models": {"llm": {"default": "vertex/gemini-2.5-flash"}}},
        },
    }
