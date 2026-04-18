"""Platform Node Executor for the Graph Compiler.

Creates a LangGraph node function that dispatches to Brain/Shield/Zero/Worker
platform services via PlatformToolRegistry. Registry-based dispatch replaces
the Phase 1 stubs.

Dispatch flow:
1. Lookup tool_binding in PlatformToolRegistry → get (executor, schema, scopes)
2. Validate config against Pydantic schema
3. Check token scopes → SecurityError if missing
4. Execute tool with validated config
5. Route output to state_output_key
"""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.events import BrainEvent

logger = get_contextunit_logger(__name__)


def _get_platform_registry():
    """Get the module-level PlatformToolRegistry singleton.

    Separate function enables test patching without import-time side effects.
    """
    from contextunity.router.cortex.graphs.compiler.platform_registry import (
        platform_registry,
    )

    return platform_registry


def make_platform_node(node_spec: dict, config: dict):
    """Create a LangGraph node for platform service calls.

    Dispatches through PlatformToolRegistry — typed, scope-checked,
    config-validated platform tool execution.

    Config keys (from node_spec.config):
        state_input_key: Which state key to read input from (default: 'messages')
        state_output_key: Where to write output (default: 'final_output')
        output_mode: 'direct' to return executor result as-is (for router_* tools
                     that return full state updates), or 'wrapped' (default) to
                     wrap result in {state_output_key: result}.
    """
    node_name = node_spec.get("name", "unnamed_platform")
    tool_binding = node_spec.get("tool_binding", "")
    node_config = node_spec.get("config", {})

    # Extract routing keys from config
    state_output_key = node_config.get("state_output_key", "final_output")
    output_mode = node_config.get("output_mode", "wrapped")

    # Routing/output keys stripped from tool config validation
    _ROUTING_KEYS = ("state_input_key", "state_output_key", "output_mode")

    async def platform_executor(state: dict[str, Any]) -> dict[str, Any]:
        registry = _get_platform_registry()

        logger.info("Executing Platform Node: %s -> %s", node_name, tool_binding)

        # 1. Lookup tool in registry (raises PlatformServiceError if unknown)
        registration = registry.get(tool_binding)

        # 2. Check token scopes (raises SecurityError if missing)
        token = state.get("__token__")
        registry.check_scopes(tool_binding, token)

        # 3. Validate config against tool's Pydantic schema
        # Strip routing keys — they're not part of tool config
        tool_config_dict = {k: v for k, v in node_config.items() if k not in _ROUTING_KEYS}
        validated_config = registry.validate_config(tool_binding, tool_config_dict)

        # Phase 1.4: Emit tool_start event
        try:
            dispatch_custom_event(
                "brain_event",
                {
                    "event": BrainEvent(
                        type="tool_start",
                        node=node_name,
                        data={"tool_binding": tool_binding},
                    )
                },
            )
        except RuntimeError:
            pass

        # 4. Execute tool
        try:
            result = await registration.executor(state, validated_config)
        except PlatformServiceError:
            # Phase 1.4: Emit tool_error event
            try:
                dispatch_custom_event(
                    "brain_event",
                    {
                        "event": BrainEvent(
                            type="tool_error",
                            node=node_name,
                            data={"tool_binding": tool_binding, "error": "platform_service_error"},
                        )
                    },
                )
            except RuntimeError:
                pass
            raise
        except Exception as e:
            # Phase 1.4: Emit tool_error event
            try:
                dispatch_custom_event(
                    "brain_event",
                    {
                        "event": BrainEvent(
                            type="tool_error",
                            node=node_name,
                            data={"tool_binding": tool_binding, "error": "unexpected_error"},
                        )
                    },
                )
            except RuntimeError:
                pass
            raise PlatformServiceError(
                message=(f"Platform tool '{tool_binding}' execution failed on node '{node_name}'"),
                node_name=node_name,
                tool_binding=tool_binding,
            ) from e

        # Phase 1.4: Emit tool_end event
        try:
            dispatch_custom_event(
                "brain_event",
                {
                    "event": BrainEvent(
                        type="tool_end",
                        node=node_name,
                        data={"tool_binding": tool_binding},
                    )
                },
            )
        except RuntimeError:
            pass

        # 5. Route output — direct mode for router_* tools (state field updates),
        #    wrapped mode (default) for brain/shield/worker/zero tools.
        if output_mode == "direct":
            return result
        return {state_output_key: result}

    return platform_executor


__all__ = ["make_platform_node"]
