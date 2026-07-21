"""Graph resolution and runtime configuration tests for execution helpers."""

from __future__ import annotations

from types import SimpleNamespace

from contextunity.router.service.mixins.execution.helpers import build_run_config
from contextunity.router.service.mixins.execution.types import coerce_graph_run_config_input
from contextunity.router.service.payloads import ExecuteAgentPayload

# ── resolve_graph ─────────────────────────────────────────────────────────


class TestResolveGraph:
    def test_multi_graph_default(self):
        """resolve_graph picks 'default' entry when no sub-graph is specified."""
        from unittest.mock import MagicMock, patch

        from contextunity.router.service.mixins.execution.helpers import resolve_graph

        project_graphs = {
            "multi_project": {
                "default": "project:multi_project:matcher",
                "matcher": "project:multi_project:matcher",
                "gardener": "project:multi_project:gardener",
            }
        }

        with patch(
            "contextunity.router.service.mixins.execution.helpers.graph_registry"
        ) as mock_reg:
            mock_reg.has.side_effect = lambda n: n.startswith("project:")
            mock_reg.get.return_value = lambda: MagicMock()

            resolved = resolve_graph("multi_project", "multi_project", project_graphs)
            assert resolved.name == "project:multi_project:matcher"

    def test_multi_graph_explicit_routing(self):
        """resolve_graph routes to explicit sub-graph when colon-separated."""
        from unittest.mock import MagicMock, patch

        from contextunity.router.service.mixins.execution.helpers import resolve_graph

        project_graphs = {
            "multi_project": {
                "default": "project:multi_project:matcher",
                "matcher": "project:multi_project:matcher",
                "gardener": "project:multi_project:gardener",
            }
        }

        with patch(
            "contextunity.router.service.mixins.execution.helpers.graph_registry"
        ) as mock_reg:
            mock_reg.has.side_effect = lambda n: n.startswith("project:")
            mock_reg.get.return_value = lambda: MagicMock()

            resolved = resolve_graph("multi_project:gardener", "multi_project", project_graphs)
            assert resolved.name == "project:multi_project:gardener"


# ── graph run config ──────────────────────────────────────────────────────


class TestGraphRunConfigInput:
    def test_coerce_ignores_unknown_keys(self):
        raw = {"configurable": {"thread_id": "t1"}, "callbacks": [], "extra": 1}
        coerced = coerce_graph_run_config_input(raw)
        assert coerced == {"configurable": {"thread_id": "t1"}}

    def test_coerce_normalizes_tags(self):
        coerced = coerce_graph_run_config_input({"tags": ["a", None, 2]})
        assert coerced == {"tags": ["a", "2"]}

    def test_payload_property_coerces_once(self):
        payload = ExecuteAgentPayload(
            agent_id="demo",
            input={"messages": []},
            config={"run_name": "trace-run", "recursion_limit": 25},
        )
        assert payload.graph_run_config == {"run_name": "trace-run", "recursion_limit": 25}

    def test_coerce_rejects_unbounded_runtime_knobs(self):
        raw = {
            "recursion_limit": 10_000,
            "max_concurrency": 10_000,
        }
        assert coerce_graph_run_config_input(raw) is None

    def test_coerce_rejects_bool_runtime_knobs(self):
        raw = {
            "recursion_limit": True,
            "max_concurrency": False,
        }
        assert coerce_graph_run_config_input(raw) is None

    def test_build_run_config_injects_callbacks(self):
        from langchain_core.callbacks.base import BaseCallbackHandler

        class _Cb(BaseCallbackHandler):
            pass

        callbacks = [_Cb()]
        cfg = build_run_config({"metadata": {"k": "v"}}, callbacks)
        assert cfg["callbacks"] is callbacks
        assert cfg["metadata"] == {"k": "v"}

    def test_build_run_config_applies_default_recursion_limit(self):
        cfg = build_run_config(None, [], default_recursion_limit=12)
        assert cfg["recursion_limit"] == 12

    def test_build_run_config_user_recursion_limit_can_lower_default(self):
        cfg = build_run_config({"recursion_limit": 8}, [], default_recursion_limit=12)
        assert cfg["recursion_limit"] == 8

    def test_build_run_config_manifest_recursion_limit_caps_user_limit(self):
        cfg = build_run_config({"recursion_limit": 50}, [], default_recursion_limit=12)
        assert cfg["recursion_limit"] == 12


class TestResolveRecursionLimit:
    def _graph(self, node_count: int):
        return SimpleNamespace(nodes={f"n{i}": object() for i in range(node_count)})

    def test_maps_nested_max_retries_to_limit(self):
        from contextunity.router.service.mixins.execution.helpers import (
            resolve_recursion_limit,
        )

        project_config = {"graph": {"analytics": {"config": {"max_retries": 2}}}}
        assert (
            resolve_recursion_limit(
                project_config, "project:sample_project:analytics", self._graph(4)
            )
            == 14
        )

    def test_top_level_max_retries(self):
        from contextunity.router.service.mixins.execution.helpers import (
            resolve_recursion_limit,
        )

        project_config = {"graph": {"g": {"max_retries": 0}}}
        assert resolve_recursion_limit(project_config, "project:p:g", self._graph(3)) == 5

    def test_falls_back_to_sole_entry_when_key_missing(self):
        from contextunity.router.service.mixins.execution.helpers import (
            resolve_recursion_limit,
        )

        project_config = {"graph": {"only": {"config": {"max_retries": 1}}}}
        assert resolve_recursion_limit(project_config, "project:p:other", self._graph(2)) == 6

    def test_maps_runtime_max_retries_to_limit(self):
        """alpha8 opaque bag: max_retries lives under graph.runtime, not config."""
        from contextunity.router.service.mixins.execution.helpers import (
            resolve_recursion_limit,
        )

        project_config = {"graph": {"analytics": {"runtime": {"max_retries": 2}}}}
        assert (
            resolve_recursion_limit(
                project_config, "project:sample_project:analytics", self._graph(4)
            )
            == 14
        )

    def test_returns_none_without_max_retries(self):
        from contextunity.router.service.mixins.execution.helpers import (
            resolve_recursion_limit,
        )

        project_config = {"graph": {"g": {"config": {}}}}
        assert resolve_recursion_limit(project_config, "project:p:g", self._graph(3)) is None

    def test_returns_none_for_missing_config(self):
        from contextunity.router.service.mixins.execution.helpers import (
            resolve_recursion_limit,
        )

        assert resolve_recursion_limit(None, "project:p:g", self._graph(3)) is None


# ── execution_metadata_from_payload: allowed/denied tools ─────────────────


class TestExecutionMetadataToolLists:
    def test_allowed_tools_propagated_from_payload(self):
        """allowed_tools from wire payload must be captured in ExecutionMetadata."""
        from contextunity.router.service.mixins.execution.metadata_helpers import (
            execution_metadata_from_payload,
        )

        meta = execution_metadata_from_payload({"allowed_tools": ["sql", "search"]})
        assert meta.get("allowed_tools") == ["sql", "search"]

    def test_denied_tools_propagated_from_payload(self):
        """denied_tools from wire payload must be captured in ExecutionMetadata."""
        from contextunity.router.service.mixins.execution.metadata_helpers import (
            execution_metadata_from_payload,
        )

        meta = execution_metadata_from_payload({"denied_tools": ["dangerous_tool"]})
        assert meta.get("denied_tools") == ["dangerous_tool"]

    def test_missing_tool_lists_not_included(self):
        """Missing allowed/denied_tools does not inject empty lists."""
        from contextunity.router.service.mixins.execution.metadata_helpers import (
            execution_metadata_from_payload,
        )

        meta = execution_metadata_from_payload({"agent_id": "demo"})
        assert "allowed_tools" not in meta
        assert "denied_tools" not in meta

    def test_non_list_tool_fields_ignored(self):
        """Non-list values for allowed/denied_tools are silently dropped."""
        from contextunity.router.service.mixins.execution.metadata_helpers import (
            execution_metadata_from_payload,
        )

        meta = execution_metadata_from_payload({"allowed_tools": "sql", "denied_tools": 42})
        assert "allowed_tools" not in meta
        assert "denied_tools" not in meta
