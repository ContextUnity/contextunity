"""RED phase: Tests for Brain platform tool executors.

Tests define the contracts for brain_search, brain_memory_read/write,
brain_blackboard_read/write, brain_traverse_cell_graph, brain_upsert executors
before any implementation exists.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tokens import ContextToken


def _make_state(**kwargs):
    state = {
        "tenant_id": "test_tenant",
        "messages": [],
        "__token__": ContextToken(
            token_id="brain-tool-test",
            user_id="test-user",
            allowed_tenants=("test_tenant",),
            permissions=("brain:read", "brain:write", "memory:read", "memory:write"),
        ),
    }
    state.update(kwargs)
    return state


# ── Registration Tests ──────────────────────────────────────────────


# ── Executor Tests ──────────────────────────────────────────────────


class TestBrainSearchExecutor:
    """Test brain_search tool executor."""

    @pytest.mark.asyncio
    async def test_calls_canonical_braincell_search(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_search")

        mock_client = AsyncMock()
        mock_client.search_cells.return_value = SearchCellsResult(
            cells=(
                SearchCell(
                    id="doc-1",
                    tenant_id="test_tenant",
                    cell_kind="document",
                    content="test",
                    score=0.95,
                    source_type="test_collection",
                ),
            ),
            summary=SearchCellsSummary(
                decision="applied",
                effective_scope=SearchScope(mode="descendants", path="system", max_depth=3),
            ),
        )

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.read_search._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSearchConfig,
            )

            config = BrainSearchConfig(top_k=5, collection="test_collection")
            result = await registration.executor(
                _make_state(messages=[{"role": "user", "content": "find docs"}]),
                config,
            )

        assert "results" in result
        assert len(result["results"]) == 1
        mock_client.search_cells.assert_called_once()
        call = mock_client.search_cells.await_args.kwargs
        assert call["scope"] == SearchScope(mode="descendants", path="system", max_depth=8)
        assert result["search_summary"] == {
            "decision": "applied",
            "ranking_mode": "semantic",
            "degraded_reason": None,
            "effective_scope": {
                "mode": "descendants",
                "path": "system",
                "max_depth": 3,
            },
        }
        assert result["scope"] == {
            "mode": "descendants",
            "path": "system",
            "max_depth": 3,
        }
        assert "scope_policy_decision" not in result


class TestBrainBlackboardWriteExecutor:
    """Test brain_blackboard_write tool executor."""

    @pytest.mark.asyncio
    async def test_writes_to_blackboard(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_blackboard_write")

        mock_client = AsyncMock()
        mock_client.write_blackboard.return_value = {
            "id": "uuid-123",
            "scope_path": "test.session",
        }

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.executors._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainBlackboardWriteConfig,
            )

            config = BrainBlackboardWriteConfig(scope_path="test.session", ttl_seconds=300)
            result = await registration.executor(
                _make_state(classification={"key": "value"}),
                config,
            )

        assert "id" in result
        mock_client.write_blackboard.assert_called_once()


class TestBrainBlackboardReadExecutor:
    """Test brain_blackboard_read tool executor."""

    @pytest.mark.asyncio
    async def test_reads_from_blackboard(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_blackboard_read")

        mock_client = AsyncMock()
        mock_client.read_blackboard.return_value = {
            "records": [{"id": "uuid-123", "content": {"data": 42}}]
        }

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.executors._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainBlackboardReadConfig,
            )

            config = BrainBlackboardReadConfig(
                ids=["uuid-123"],
            )
            result = await registration.executor(_make_state(), config)

        assert "records" in result
        mock_client.read_blackboard.assert_called_once()


class TestBrainSynapseQueryExecutor:
    """Test brain_synapse_query tool executor."""

    @pytest.mark.asyncio
    async def test_calls_brain_client_query_synapses(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_query")

        mock_client = AsyncMock()
        mock_client.query_synapses.return_value = [{"id": "syn-1", "q_composite": 0.8}]

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.read_synapse._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseQueryConfig,
            )

            config = BrainSynapseQueryConfig(min_q=0.75, limit=5)
            result = await registration.executor(_make_state(), config)

        assert result["synapses"] == [{"id": "syn-1", "q_composite": 0.8}]
        assert result["cache_hit"] is False
        mock_client.query_synapses.assert_called_once()

    @pytest.mark.asyncio
    async def test_second_call_with_identical_params_hits_cache(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_query")

        mock_client = AsyncMock()
        mock_client.query_synapses.return_value = [{"id": "syn-1"}]

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.read_synapse._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseQueryConfig,
            )

            config = BrainSynapseQueryConfig(min_q=0.7, limit=3)
            first = await registration.executor(_make_state(), config)
            # Simulate the merged `dynamic` state a real graph run would carry
            # forward from the first call's output into the second.
            state_with_cache = _make_state(
                dynamic={"_synapse_query_cache": first["_synapse_query_cache"]}
            )
            second = await registration.executor(state_with_cache, config)

        assert second["cache_hit"] is True
        assert second["synapses"] == [{"id": "syn-1"}]
        mock_client.query_synapses.assert_called_once()

    @pytest.mark.asyncio
    async def test_different_params_do_not_share_cache(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_query")

        mock_client = AsyncMock()
        mock_client.query_synapses.return_value = [{"id": "syn-1"}]

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.read_synapse._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseQueryConfig,
            )

            first = await registration.executor(_make_state(), BrainSynapseQueryConfig(limit=3))
            state_with_cache = _make_state(
                dynamic={"_synapse_query_cache": first["_synapse_query_cache"]}
            )
            second = await registration.executor(state_with_cache, BrainSynapseQueryConfig(limit=5))

        assert second["cache_hit"] is False
        assert mock_client.query_synapses.call_count == 2


class TestBrainSynapseRecordExecutor:
    """Test brain_synapse_record tool executor."""

    @pytest.mark.asyncio
    async def test_records_from_state_input_key(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_record")

        mock_client = AsyncMock()
        mock_client.record_synapse.return_value = {"id": "syn-1", "q_action": 0.5}

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.executors._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseRecordConfig,
            )

            config = BrainSynapseRecordConfig(action_type="tool_call", state_input_key="verdict")
            state = _make_state(dynamic={"verdict": {"valid": True}}, _last_node="worker")
            result = await registration.executor(state, config)

        assert result["id"] == "syn-1"
        _, kwargs = mock_client.record_synapse.call_args
        assert kwargs["action_data"] == {"valid": True}
        assert kwargs["node_name"] == "worker"
        assert kwargs["action_type"] == "tool_call"

    @pytest.mark.asyncio
    async def test_falls_back_to_final_output_when_no_state_input_key(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_record")

        mock_client = AsyncMock()
        mock_client.record_synapse.return_value = {"id": "syn-2"}

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.executors._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseRecordConfig,
            )

            config = BrainSynapseRecordConfig(action_type="plan")
            state = _make_state(final_output={"answer": 42})
            await registration.executor(state, config)

        _, kwargs = mock_client.record_synapse.call_args
        assert kwargs["action_data"] == {"answer": 42}


class TestBrainSynapseUpdateQExecutor:
    """Test brain_synapse_update_q tool executor."""

    @pytest.mark.asyncio
    async def test_updates_synapse_from_state_synapse_id(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_update_q")

        mock_client = AsyncMock()
        mock_client.update_synapse_q.return_value = {"id": "syn-1", "q_action": 0.9}

        with patch(
            "contextunity.router.cortex.compiler.platform_tools.brain.executors._get_brain_client",
            return_value=mock_client,
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseUpdateQConfig,
            )

            config = BrainSynapseUpdateQConfig(q_action=0.9)
            state = _make_state(dynamic={"synapse_id": "syn-1", "event_id": "evt-1"})
            result = await registration.executor(state, config)

        assert result["q_action"] == 0.9
        _, kwargs = mock_client.update_synapse_q.call_args
        assert kwargs["synapse_id"] == "syn-1"
        assert kwargs["event_id"] == "evt-1"

    @pytest.mark.asyncio
    async def test_q_update_requires_reward_provenance(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainSynapseUpdateQConfig,
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_update_q")

        config = BrainSynapseUpdateQConfig(q_action=0.9)
        state = _make_state(dynamic={"synapse_id": "syn-1"})

        with pytest.raises(PlatformServiceError, match="review_id or event_id"):
            await registration.executor(state, config)

    @pytest.mark.asyncio
    async def test_missing_synapse_id_raises(self):
        from contextunity.core.exceptions import PlatformServiceError

        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_update_q")

        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainSynapseUpdateQConfig,
        )

        config = BrainSynapseUpdateQConfig()
        with pytest.raises(PlatformServiceError):
            await registration.executor(_make_state(), config)


# ── Config Validation Tests ─────────────────────────────────────────


class TestBrainToolConfigs:
    """Test config schemas for brain tools."""

    def test_search_config_defaults(self):
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainSearchConfig,
        )

        config = BrainSearchConfig()
        assert config.top_k == 10
        assert config.collection == "default"

    def test_blackboard_write_config_requires_scope(self):
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainBlackboardWriteConfig,
        )

        config = BrainBlackboardWriteConfig(scope_path="test.path")
        assert config.scope_path == "test.path"
        assert config.ttl_seconds is None

    def test_blackboard_read_config_requires_ids(self):
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            BrainBlackboardReadConfig,
        )

        with pytest.raises(Exception):
            BrainBlackboardReadConfig()  # ids is required


class TestMemoryInjectionFailedEvent:
    """brain_memory_read and brain_synapse_query dispatch a typed
    memory_injection_failed event on Brain-call failure, then re-raise —
    the graph run still fails; this only adds observability."""

    @pytest.mark.asyncio
    async def test_memory_read_failure_emits_event_and_reraises(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_memory_read")

        mock_client = AsyncMock()
        mock_client.query_conversation_history.side_effect = ConnectionError("brain down")

        dispatched: list[tuple[str, dict]] = []
        with (
            patch(
                "contextunity.router.cortex.compiler.platform_tools.brain.read_memory._get_brain_client",
                return_value=mock_client,
            ),
            patch(
                "contextunity.router.cortex.compiler.platform_tools.brain.read_common.dispatch_custom_event",
                side_effect=lambda name, payload: dispatched.append((name, payload)),
            ),
            patch(
                "contextunity.router.cortex.compiler.dlq0.write_router_dlq_event",
                new_callable=AsyncMock,
            ),
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainMemoryReadConfig,
            )

            with pytest.raises(ConnectionError, match="brain down"):
                await registration.executor(_make_state(), BrainMemoryReadConfig())

        assert len(dispatched) == 1
        event_name, payload = dispatched[0]
        assert event_name == "memory_injection_failed"
        assert payload["event_type"] == "memory_injection_failed"
        assert payload["fault_class"] == "infra_fault"
        assert payload["component"] == "brain_memory_read"
        assert payload["tenant_id"] == "test_tenant"

    @pytest.mark.asyncio
    async def test_synapse_query_failure_emits_event_and_reraises(self):
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_query")

        mock_client = AsyncMock()
        mock_client.query_synapses.side_effect = ConnectionError("brain down")

        dispatched: list[tuple[str, dict]] = []
        with (
            patch(
                "contextunity.router.cortex.compiler.platform_tools.brain.read_synapse._get_brain_client",
                return_value=mock_client,
            ),
            patch(
                "contextunity.router.cortex.compiler.platform_tools.brain.read_common.dispatch_custom_event",
                side_effect=lambda name, payload: dispatched.append((name, payload)),
            ),
            patch(
                "contextunity.router.cortex.compiler.dlq0.write_router_dlq_event",
                new_callable=AsyncMock,
            ),
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseQueryConfig,
            )

            with pytest.raises(ConnectionError, match="brain down"):
                await registration.executor(_make_state(), BrainSynapseQueryConfig())

        assert len(dispatched) == 1
        event_name, payload = dispatched[0]
        assert event_name == "memory_injection_failed"
        assert payload["component"] == "brain_synapse_query"

    @pytest.mark.asyncio
    async def test_synapse_query_cache_hit_never_calls_client_so_no_event(self):
        """A cache hit skips the Brain call entirely — nothing to fail."""
        from contextunity.router.cortex.compiler.platform_registry import (
            PlatformToolRegistry,
        )
        from contextunity.router.cortex.compiler.platform_tools.brain import (
            register_brain_tools,
        )

        registry = PlatformToolRegistry()
        register_brain_tools(registry)
        registration = registry.get("brain_synapse_query")

        mock_client = AsyncMock()
        mock_client.query_synapses.return_value = [{"id": "syn-1"}]

        dispatched: list[tuple[str, dict]] = []
        with (
            patch(
                "contextunity.router.cortex.compiler.platform_tools.brain.read_synapse._get_brain_client",
                return_value=mock_client,
            ),
            patch(
                "contextunity.router.cortex.compiler.platform_tools.brain.read_common.dispatch_custom_event",
                side_effect=lambda name, payload: dispatched.append((name, payload)),
            ),
        ):
            from contextunity.router.cortex.compiler.platform_tools.brain import (
                BrainSynapseQueryConfig,
            )

            config = BrainSynapseQueryConfig(limit=3)
            first = await registration.executor(_make_state(), config)
            state_with_cache = _make_state(
                dynamic={"_synapse_query_cache": first["_synapse_query_cache"]}
            )
            await registration.executor(state_with_cache, config)

        assert dispatched == []


def test_brain_search_exact_scope_uses_canonical_absent_depth() -> None:
    from contextunity.router.cortex.compiler.platform_tools.brain.schemas import BrainSearchConfig

    assert BrainSearchConfig(scope_match="exact").max_depth is None
    with pytest.raises(ValueError, match="exact SearchScope forbids max_depth"):
        BrainSearchConfig(scope_match="exact", max_depth=0)
    with pytest.raises(ValueError, match="exact SearchScope forbids max_depth"):
        BrainSearchConfig(scope_match="exact", max_depth=1)
