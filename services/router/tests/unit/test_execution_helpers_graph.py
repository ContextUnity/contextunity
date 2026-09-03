"""Graph resolution and runtime configuration tests for execution helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from contextunity.core.types import JsonDict, WireValue
from langchain_core.callbacks.base import BaseCallbackHandler
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.types.graph import GraphNodeExecutor
from contextunity.router.cortex.types.project import RegisteredProjectConfig
from contextunity.router.service.mixins.execution.helpers import (
    build_run_config,
    resolve_recursion_limit,
)
from contextunity.router.service.mixins.execution.metadata_helpers import (
    execution_metadata_from_payload,
)
from contextunity.router.service.mixins.execution.types import coerce_graph_run_config_input
from contextunity.router.service.payloads import ExecuteAgentPayload

# ── graph run config ──────────────────────────────────────────────────────


class GraphNodeFixture:
    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
    ) -> object:
        return input


class GraphFixture:
    def __init__(self, node_count: int) -> None:
        self.nodes: dict[str, GraphNodeExecutor] = {
            f"node-{index}": GraphNodeFixture() for index in range(node_count)
        }

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        return input

    async def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncIterator[dict[str, object]]:
        if input is None:
            yield {}


class TestGraphRunConfigInput:
    def test_coerce_ignores_unknown_keys(self):
        raw: dict[str, WireValue] = {
            "configurable": {"thread_id": "t1"},
            "callbacks": [],
            "extra": 1,
        }
        coerced = coerce_graph_run_config_input(raw)
        assert coerced == {"configurable": {"thread_id": "t1"}}

    def test_coerce_normalizes_tags(self):
        raw: dict[str, WireValue] = {"tags": ["a", None, 2]}
        coerced = coerce_graph_run_config_input(raw)
        assert coerced == {"tags": ["a", "2"]}

    def test_payload_property_coerces_once(self):
        payload = ExecuteAgentPayload(
            agent_id="demo",
            input={"messages": []},
            config={"run_name": "trace-run", "recursion_limit": 25},
        )
        assert payload.graph_run_config == {"run_name": "trace-run", "recursion_limit": 25}

    @pytest.mark.parametrize(
        "raw",
        [
            {"recursion_limit": 10_000, "max_concurrency": 10_000},
            {"recursion_limit": True, "max_concurrency": False},
        ],
    )
    def test_coerce_rejects_invalid_runtime_knobs(self, raw: dict[str, WireValue]):
        assert coerce_graph_run_config_input(raw) is None

    def test_build_run_config_injects_callbacks(self):
        callbacks = [BaseCallbackHandler()]
        cfg = build_run_config({"metadata": {"k": "v"}}, callbacks)
        assert cfg.get("callbacks") is callbacks
        assert cfg.get("metadata") == {"k": "v"}

    def test_build_run_config_applies_default_recursion_limit(self):
        cfg = build_run_config(None, [], default_recursion_limit=12)
        assert cfg.get("recursion_limit") == 12

    def test_build_run_config_user_recursion_limit_can_lower_default(self):
        cfg = build_run_config({"recursion_limit": 8}, [], default_recursion_limit=12)
        assert cfg.get("recursion_limit") == 8

    def test_build_run_config_manifest_recursion_limit_caps_user_limit(self):
        cfg = build_run_config({"recursion_limit": 50}, [], default_recursion_limit=12)
        assert cfg.get("recursion_limit") == 12


class TestResolveRecursionLimit:
    def test_maps_nested_max_retries_to_limit(self):
        project_config: RegisteredProjectConfig = {
            "graph": {"analytics": {"config": {"max_retries": 2}}}
        }
        assert (
            resolve_recursion_limit(
                project_config,
                "project:sample_project:analytics",
                GraphFixture(4),
            )
            == 14
        )

    def test_top_level_max_retries(self):
        project_config: RegisteredProjectConfig = {"graph": {"g": {"max_retries": 0}}}
        graph = GraphFixture(3)
        assert resolve_recursion_limit(project_config, "project:p:g", graph) == 5

    def test_falls_back_to_sole_entry_when_key_missing(self):
        project_config: RegisteredProjectConfig = {
            "graph": {"only": {"config": {"max_retries": 1}}}
        }
        graph = GraphFixture(2)
        assert resolve_recursion_limit(project_config, "project:p:other", graph) == 6

    def test_maps_runtime_max_retries_to_limit(self):
        project_config: RegisteredProjectConfig = {
            "graph": {"analytics": {"runtime": {"max_retries": 2}}}
        }
        assert (
            resolve_recursion_limit(
                project_config,
                "project:sample_project:analytics",
                GraphFixture(4),
            )
            == 14
        )

    def test_returns_none_without_max_retries(self):
        project_config: RegisteredProjectConfig = {"graph": {"g": {"config": {}}}}
        graph = GraphFixture(3)
        assert resolve_recursion_limit(project_config, "project:p:g", graph) is None

    def test_returns_none_for_missing_config(self):
        graph = GraphFixture(3)
        assert resolve_recursion_limit(None, "project:p:g", graph) is None


# ── execution_metadata_from_payload: allowed/denied tools ─────────────────


class TestExecutionMetadataToolLists:
    def test_allowed_tools_propagated_from_payload(self):
        meta: JsonDict = {"allowed_tools": ["sql", "search"]}
        metadata = execution_metadata_from_payload(meta)
        assert metadata.get("allowed_tools") == ["sql", "search"]

    def test_denied_tools_propagated_from_payload(self):
        meta: JsonDict = {"denied_tools": ["dangerous_tool"]}
        metadata = execution_metadata_from_payload(meta)
        assert metadata.get("denied_tools") == ["dangerous_tool"]

    def test_missing_tool_lists_not_included(self):
        meta: JsonDict = {"agent_id": "demo"}
        metadata = execution_metadata_from_payload(meta)
        assert "allowed_tools" not in metadata
        assert "denied_tools" not in metadata

    def test_non_list_tool_fields_ignored(self):
        meta: JsonDict = {"allowed_tools": "sql", "denied_tools": 42}
        metadata = execution_metadata_from_payload(meta)
        assert "allowed_tools" not in metadata
        assert "denied_tools" not in metadata


pytestmark = pytest.mark.ordinary
