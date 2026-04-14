import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from contextunity.core.exceptions import FederatedToolTimeout, PlatformServiceError

from contextunity.router.cortex.graphs.compiler.node_executors.federated import (
    make_federated_node,
)
from contextunity.router.cortex.graphs.compiler.node_executors.llm import make_llm_node
from contextunity.router.cortex.graphs.compiler.node_executors.platform import (
    make_platform_node,
)


def _make_state(**kwargs):
    """Fixture to generate generic state for testing node executors."""
    state = {
        "tenant_id": "test_tenant",
        "messages": [],
    }
    state.update(kwargs)
    return state


@pytest.mark.asyncio
async def test_llm_node_executor():
    """Test LLM Node execution and output key routing."""
    node_spec = {
        "name": "analyze_intent",
        "type": "llm",
        "config": {
            "model": "gpt-4o",
            "prompt_ref": "some_prompt",
            "state_output_key": "classification",
        },
    }

    with patch(
        "contextunity.router.cortex.graphs.compiler.node_executors.llm._get_model_registry"
    ) as mock_get_registry:
        mock_model = AsyncMock()
        mock_model.ainvoke.return_value = MagicMock(content="result_content")
        mock_get_registry.return_value.create_llm.return_value = mock_model

        executor = make_llm_node(node_spec, {})
        result = await executor(_make_state(messages=[{"role": "user", "content": "test"}]))

        # The output should route to the config-specified 'state_output_key'
        assert "classification" in result
        assert result["classification"] == "result_content"
        mock_get_registry.return_value.create_llm.assert_called_once()
        mock_model.ainvoke.assert_called_once()


@pytest.mark.asyncio
async def test_federated_node_executor():
    """Test Federated Node execution and tagging."""
    node_spec = {
        "name": "fetch_custom_data",
        "type": "tool",
        "tool_binding": "user_custom_tool",
        "config": {
            "timeout": 10,
            "state_input_key": "some_query",
            "state_output_key": "products",
        },
    }

    with patch(
        "contextunity.router.cortex.graphs.compiler.node_executors.federated._get_stream_executor_manager"
    ) as mock_get_manager:
        mock_manager = MagicMock()
        mock_manager.execute = AsyncMock(return_value={"fetched": 123})
        mock_get_manager.return_value = mock_manager

        executor = make_federated_node(node_spec, {})
        result = await executor(_make_state(some_query="find things"))

        assert "products" in result
        output = result["products"]
        # Output MUST be tagged as untrusted
        assert output.get("__untrusted__") is True
        assert output.get("__source__") == "federated:user_custom_tool"
        assert output.get("fetched") == 123


@pytest.mark.asyncio
async def test_federated_node_timeout():
    """Test Federated Node timeout handling — wraps TimeoutError as FederatedToolTimeout."""
    node_spec = {
        "name": "slow_tool",
        "tool_binding": "slow_action",
        "config": {"timeout": 5},
    }

    with patch(
        "contextunity.router.cortex.graphs.compiler.node_executors.federated._get_stream_executor_manager"
    ) as mock_get_manager:
        mock_manager = MagicMock()
        mock_manager.execute = AsyncMock(side_effect=asyncio.TimeoutError())
        mock_get_manager.return_value = mock_manager

        executor = make_federated_node(node_spec, {})

        with pytest.raises(FederatedToolTimeout) as exc:
            await executor(_make_state())

        assert exc.value.details.get("node_name") == "slow_tool"
        assert exc.value.details.get("tool_binding") == "slow_action"


@pytest.mark.asyncio
async def test_platform_node_executor():
    """Test Platform Node execution configuration parsing."""
    node_spec = {
        "name": "save_to_memory",
        "type": "platform",
        "tool_binding": "brain_blackboard_write",
        "config": {
            "state_input_key": "classification",
        },
    }

    executor = make_platform_node(node_spec, {})

    with pytest.raises(PlatformServiceError) as exc:
        await executor(_make_state(classification="test payload"))

    assert exc.value.details.get("tool_binding") == "brain_blackboard_write"


@pytest.mark.asyncio
async def test_federated_node_non_timeout_error():
    """Non-timeout federated errors raise PlatformServiceError, not FederatedToolTimeout."""
    node_spec = {
        "name": "broken_tool",
        "tool_binding": "broken_action",
        "config": {"timeout": 5},
    }

    with patch(
        "contextunity.router.cortex.graphs.compiler.node_executors.federated._get_stream_executor_manager"
    ) as mock_get_manager:
        mock_manager = MagicMock()
        mock_manager.execute = AsyncMock(side_effect=ConnectionError("connection refused"))
        mock_get_manager.return_value = mock_manager

        executor = make_federated_node(node_spec, {})

        with pytest.raises(PlatformServiceError) as exc:
            await executor(_make_state())

        assert exc.value.details.get("node_name") == "broken_tool"
        # Must NOT be FederatedToolTimeout
        assert not isinstance(exc.value, FederatedToolTimeout)
