"""Federated Node Executor for the Graph Compiler.

Creates a LangGraph node function that executes a federated tool
via the BiDi stream_executor_manager. Output is tagged as untrusted.
"""

from __future__ import annotations

import asyncio
from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import FederatedToolTimeout, PlatformServiceError

logger = get_contextunit_logger(__name__)

# Maximum allowed timeout for federated tools (seconds)
_MAX_FEDERATED_TIMEOUT: int = 300


def _get_stream_executor_manager():
    """Lazy import to avoid circular dependencies at module level."""
    from contextunity.router.service.stream_executors import (
        get_stream_executor_manager,
    )

    return get_stream_executor_manager()


def make_federated_node(node_spec: dict, config: dict):
    """Create a real LangGraph node for federated tool execution (BiDi).

    Executes a tool in the consumer project's process via BiDi gRPC stream.
    Router never sees the actual data — zero-knowledge execution.

    M2.6: Output is tagged as untrusted (federated tool output cannot be trusted).

    Config keys (from node_spec.config):
        timeout: Execution timeout in seconds (default: 60, max: 300)
        state_input_key: Which state key to pass as tool args (default: 'messages')
        state_output_key: Where to store results (default: 'final_output')
    """
    node_name = node_spec.get("name", "unnamed_federated")
    tool_binding = node_spec.get("tool_binding", "")
    node_config = node_spec.get("config", {})

    raw_timeout = node_config.get("timeout", 60)
    timeout = min(max(int(raw_timeout), 1), _MAX_FEDERATED_TIMEOUT)
    state_input_key = node_config.get("state_input_key", "messages")
    state_output_key = node_config.get("state_output_key", "final_output")

    async def federated_executor(state: dict[str, Any]) -> dict[str, Any]:
        logger.info(
            "Executing Federated Node: %s -> %s (timeout: %ds)",
            node_name,
            tool_binding,
            timeout,
        )

        manager = _get_stream_executor_manager()
        tenant_id = state.get("tenant_id", "default")
        input_data = state.get(state_input_key, {})

        try:
            result = await asyncio.wait_for(
                manager.execute(
                    tool_name=tool_binding,
                    args=input_data if isinstance(input_data, dict) else {"data": input_data},
                    target_project=tenant_id,
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError as e:
            raise FederatedToolTimeout(
                message=(
                    f"Node '{node_name}' federated tool '{tool_binding}' "
                    f"did not respond within {timeout}s deadline."
                ),
                node_name=node_name,
                tool_binding=tool_binding,
                timeout_seconds=timeout,
            ) from e
        except FederatedToolTimeout:
            raise
        except PlatformServiceError:
            raise
        except Exception as e:
            raise PlatformServiceError(
                message=(f"Node '{node_name}' federated tool '{tool_binding}' execution failed"),
                node_name=node_name,
                tool_binding=tool_binding,
            ) from e

        # M2.6: Tag output as untrusted — federated source cannot be trusted
        tagged_result = {
            "__untrusted__": True,
            "__source__": f"federated:{tool_binding}",
        }
        if isinstance(result, dict):
            tagged_result.update(result)
        else:
            tagged_result["data"] = result

        return {state_output_key: tagged_result}

    return federated_executor


__all__ = ["make_federated_node"]
