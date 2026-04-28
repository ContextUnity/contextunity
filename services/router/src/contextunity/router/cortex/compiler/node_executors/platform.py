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

import time
from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ContextUnityError, PlatformServiceError
from contextunity.core.manifest.helpers import parse_tool_ref
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.events import BrainEvent

logger = get_contextunit_logger(__name__)


_registry_initialized = False


def _get_platform_registry():
    """Get the module-level PlatformToolRegistry singleton.

    Lazy-initializes platform tools on first access. This ensures all
    platform tools (brain_*, shield_*, zero_*, worker_*, router_*) are
    registered before any platform node attempts to use them.

    Separate function enables test patching without import-time side effects.
    """
    global _registry_initialized

    from contextunity.router.cortex.compiler.platform_registry import (
        platform_registry,
    )

    if not _registry_initialized:
        from contextunity.router.cortex.compiler.platform_tools import (
            register_all_platform_tools,
        )

        register_all_platform_tools(platform_registry)
        _registry_initialized = True

    return platform_registry


def get_platform_required_scopes(tool_name: str) -> list[str]:
    """Return required scopes for a registered platform tool."""
    registry = _get_platform_registry()
    return list(registry.get(tool_name).required_scopes)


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
    _kind, parsed_tool_name = (
        parse_tool_ref(tool_binding) if isinstance(tool_binding, str) else ("", "")
    )
    tool_name = node_spec.get("tool_name", parsed_tool_name)
    tool_kind = node_spec.get("tool_kind", "platform")
    node_config = node_spec.get("config", {})
    node_meta = node_spec.get("meta", {}) if isinstance(node_spec.get("meta"), dict) else {}
    if isinstance(tool_name, str) and tool_name.startswith("platform:"):
        tool_name = tool_name[len("platform:") :]
    elif isinstance(tool_name, str) and tool_name.startswith("federated:"):
        tool_name = tool_name[len("federated:") :]

    # Extract routing keys from config
    state_output_key = node_config.get("state_output_key", "final_output")
    output_mode = node_config.get("output_mode", "wrapped")

    # Routing/output keys stripped from tool config validation
    _ROUTING_KEYS = ("state_input_key", "state_output_key", "output_mode")

    async def platform_executor(state: dict[str, Any]) -> dict[str, Any]:
        registry = _get_platform_registry()

        logger.debug("Executing Platform Node: %s -> %s", node_name, tool_binding)

        # 1. Lookup tool in registry (raises PlatformServiceError if unknown)
        registration = registry.get(tool_name)

        # 2. Check token scopes (raises SecurityError if missing)
        from contextunity.router.core.context import get_current_access_token

        token = state.get("__token__") or get_current_access_token()
        registry.check_scopes(tool_name, token)
        if token is not None and state.get("__token__") is None:
            state = {**state, "__token__": token}

        # 3. Validate config against tool's Pydantic schema
        # Strip routing keys — they're not part of tool config
        tool_config_dict = {k: v for k, v in node_config.items() if k not in _ROUTING_KEYS}
        validated_config = registry.validate_config(tool_name, tool_config_dict)
        started_at = time.perf_counter()

        # 4. Execute tool
        try:
            result = await registration.executor(state, validated_config)
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            payload = {
                "status": "ok",
                "duration_ms": duration_ms,
                "tool_kind": tool_kind,
                "tool_binding": tool_binding,
                "handler": node_meta.get("handler", tool_name),
                "source": node_meta.get("source", "platform_registry"),
                "toolkit": node_meta.get("toolkit"),
                "args": state.get("args") if hasattr(state, "get") else None,
                "result": result,
                "error": None,
            }
            try:
                dispatch_custom_event(
                    "brain_event",
                    {"event": BrainEvent(type="tool_result", node=node_name, data=payload)},
                )
            except RuntimeError:
                pass
        except PlatformServiceError as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            # Phase 1.4: Emit tool_error event
            try:
                dispatch_custom_event(
                    "brain_event",
                    {
                        "event": BrainEvent(
                            type="tool_result",
                            node=node_name,
                            data={
                                "status": "error",
                                "duration_ms": duration_ms,
                                "tool_kind": tool_kind,
                                "tool_binding": tool_binding,
                                "handler": node_meta.get("handler", tool_name),
                                "source": node_meta.get("source", "platform_registry"),
                                "toolkit": node_meta.get("toolkit"),
                                "args": state.get("args") if hasattr(state, "get") else None,
                                "result": None,
                                "error": {
                                    "code": "platform_service_error",
                                    "message": e.message,
                                    "retryable": False,
                                },
                            },
                        )
                    },
                )
            except RuntimeError:
                pass
            raise
        except ContextUnityError:
            raise
        except Exception as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            # Phase 1.4: Emit tool_error event
            try:
                dispatch_custom_event(
                    "brain_event",
                    {
                        "event": BrainEvent(
                            type="tool_result",
                            node=node_name,
                            data={
                                "status": "error",
                                "duration_ms": duration_ms,
                                "tool_kind": tool_kind,
                                "tool_binding": tool_binding,
                                "handler": node_meta.get("handler", tool_name),
                                "source": node_meta.get("source", "platform_registry"),
                                "toolkit": node_meta.get("toolkit"),
                                "args": state.get("args") if hasattr(state, "get") else None,
                                "result": None,
                                "error": {
                                    "code": "execution_error",
                                    "message": str(e),
                                    "retryable": False,
                                },
                            },
                        )
                    },
                )
            except RuntimeError:
                pass
            raise PlatformServiceError(
                message=(f"Platform tool '{tool_name}' execution failed on node '{node_name}'"),
                node_name=node_name,
                tool_binding=tool_name,
            ) from e

        # 5. Route output — direct mode for router_* tools (state field updates),
        #    wrapped mode (default) for brain/shield/worker/zero tools.
        if output_mode == "direct":
            if isinstance(result, dict):
                result["_last_node"] = node_name
            return result
        return {state_output_key: result, "_last_node": node_name}

    return platform_executor


__all__ = ["get_platform_required_scopes", "make_platform_node"]
