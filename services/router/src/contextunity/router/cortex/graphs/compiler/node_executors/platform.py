"""Platform Node Executor for the Graph Compiler.

Creates a LangGraph node function that dispatches to Brain/Shield/Zero/Worker
platform services via gRPC. Prefix-based routing.

Phase 1: Only brain_blackboard_* tools are registered.
All other platform tools are stubbed until Phase 2 (PlatformToolRegistry).
"""

from __future__ import annotations

import logging
from typing import Any

from contextunity.core.exceptions import PlatformServiceError

logger = logging.getLogger(__name__)

# Known service prefixes for dispatch validation
_KNOWN_PREFIXES = ("brain_", "shield_", "zero_", "worker_", "language_")


def make_platform_node(node_spec: dict, config: dict):
    """Create a LangGraph node for platform service calls.

    Dispatches to the appropriate service based on tool_binding prefix.
    Phase 1: All platform tools are stubbed except brain_blackboard_*.
    Phase 2: PlatformToolRegistry will handle registration and dispatch.

    Config keys (from node_spec.config):
        state_input_key: Which state key to read input from (default: 'messages')
        state_output_key: Where to write output (default: 'final_output')
    """
    node_name = node_spec.get("name", "unnamed_platform")
    tool_binding = node_spec.get("tool_binding", "")

    # Validate prefix at build time
    service_prefix = None
    for prefix in _KNOWN_PREFIXES:
        if tool_binding.startswith(prefix):
            service_prefix = prefix.rstrip("_")
            break

    async def platform_executor(state: dict[str, Any]) -> dict[str, Any]:
        logger.info(
            "Executing Platform Node: %s -> %s (service: %s)",
            node_name,
            tool_binding,
            service_prefix,
        )

        if service_prefix is None:
            raise PlatformServiceError(
                message=(
                    f"Unknown platform service prefix in tool '{tool_binding}' "
                    f"on node '{node_name}'. "
                    f"Expected prefixes: {sorted(_KNOWN_PREFIXES)}"
                ),
                node_name=node_name,
                tool_binding=tool_binding,
            )

        # Phase 1: All platform tools are stubbed.
        # Phase 2 will replace this with PlatformToolRegistry lookup + dispatch.
        raise PlatformServiceError(
            message=(
                f"Platform tool '{tool_binding}' is not yet registered. "
                "Register it in PlatformToolRegistry (Phase 2)."
            ),
            node_name=node_name,
            tool_binding=tool_binding,
            service=service_prefix,
        )

    return platform_executor


__all__ = ["make_platform_node"]
