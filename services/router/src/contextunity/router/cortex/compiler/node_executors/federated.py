"""Federated Node Executor for the Graph Compiler.

Creates a LangGraph node function that executes a federated tool
via the BiDi stream_executor_manager. Output is tagged as untrusted.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import (
    ContextUnityError,
    FederatedToolTimeout,
    GraphBuilderError,
    PlatformServiceError,
)
from contextunity.core.manifest.helpers import parse_tool_ref
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.events import BrainEvent

logger = get_contextunit_logger(__name__)

# Maximum allowed timeout for federated tools (seconds)
_MAX_FEDERATED_TIMEOUT: int = 300

# Connection retry: attempt a few times with delays before reporting failure.
_CONN_RETRY_ATTEMPTS: int = 3
_CONN_RETRY_DELAYS: tuple[float, ...] = (3.0, 5.0, 8.0)

# Error messages that indicate a stream/connection-level failure
# (as opposed to a data-level error like "invalid SQL syntax")
_CONNECTION_ERROR_PATTERNS = (
    "connection is closed",
    "stream disconnected",
    "stream not available",
    "no active stream",
    "connection reset",
    "connection refused",
    "broken pipe",
)


def _is_connection_error(error_msg: str) -> bool:
    """Check if an error message indicates a connection-level failure."""
    lower = error_msg.lower()
    return any(p in lower for p in _CONNECTION_ERROR_PATTERNS)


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
    kind, parsed_tool_name = (
        parse_tool_ref(tool_binding) if isinstance(tool_binding, str) else ("", "")
    )
    if kind != "federated" or not parsed_tool_name:
        raise GraphBuilderError(
            message=(
                f"Federated node '{node_name}' tool_binding must use 'federated:<name>'; "
                f"got '{tool_binding}'."
            ),
            node_name=node_name,
        )
    tool_name = node_spec.get("tool_name", parsed_tool_name)
    tool_kind = node_spec.get("tool_kind", "federated")
    node_config = node_spec.get("config", {})
    node_meta = node_spec.get("meta", {}) if isinstance(node_spec.get("meta"), dict) else {}
    if isinstance(tool_name, str) and tool_name.startswith("federated:"):
        tool_name = tool_name[len("federated:") :]
    elif isinstance(tool_name, str) and tool_name.startswith("platform:"):
        tool_name = tool_name[len("platform:") :]

    raw_timeout = node_config.get("timeout", 60)
    timeout = min(max(int(raw_timeout), 1), _MAX_FEDERATED_TIMEOUT)
    state_input_key = node_config.get("state_input_key", "messages")
    state_input_fields = node_config.get("state_input_fields")
    state_output_key = node_config.get("state_output_key", "final_output")

    async def federated_executor(state: dict[str, Any]) -> dict[str, Any]:
        logger.debug(
            "Executing Federated Node: %s -> %s (timeout: %ds)",
            node_name,
            tool_binding,
            timeout,
        )

        manager = _get_stream_executor_manager()

        # Resolve project_id from ContextToken (SPOT: Token is Single Point of Truth)
        from contextunity.router.core.context import get_current_access_token

        project_id = "default"
        ctx_token = get_current_access_token()
        if ctx_token and ctx_token.allowed_tenants:
            project_id = ctx_token.allowed_tenants[0]

        # ── Build tool args from state ──
        # Two modes:
        #   state_input_fields: ["sql", "format"]  → args = {sql: state["sql"], format: state["format"]}
        #   state_input_key: "messages"             → args = state["messages"] (legacy, dict passthrough)
        if state_input_fields:
            final_args = {}
            for field in state_input_fields:
                val = state.get(field)
                if val is not None:
                    final_args[field] = val
            logger.debug(
                "Federated %s: built args from state fields %s", node_name, list(final_args.keys())
            )
        else:
            input_data = state.get(state_input_key, {})
            if isinstance(input_data, dict):
                final_args = input_data
            else:
                final_args = {"data": input_data}

        # Skip execution if upstream set an error
        # Check both state-level error (TypedDict) and error inside the input dict
        # (from output_format=json failure: final_output = {"error": "..."})
        upstream_error = state.get("error")
        if not upstream_error and isinstance(final_args, dict):
            upstream_error = final_args.get("error")
        if upstream_error:
            logger.info(
                "Federated %s: skipping — upstream error: %s",
                node_name,
                str(upstream_error)[:200],
            )
            return {state_output_key: {"error": upstream_error, "__skipped__": True}}

        logger.debug(
            "Federated %s: sending args keys=%s to %s",
            node_name,
            list(final_args.keys()),
            tool_name,
        )

        started_at = time.perf_counter()
        try:
            # Retry loop for connection-level errors.
            # Two failure modes, unified into one path:
            #   1. Exception: stream not registered yet (project reconnecting)
            #   2. Dict result: SDK reports "{error: 'connection is closed'}"
            last_conn_error = ""
            for attempt in range(_CONN_RETRY_ATTEMPTS):
                conn_error = ""
                try:
                    result = await asyncio.wait_for(
                        manager.execute(
                            project_id=project_id,
                            tool_name=tool_name,
                            args=final_args,
                        ),
                        timeout=timeout,
                    )
                    # Check for connection-level error in result dict
                    if isinstance(result, dict) and "error" in result and not result.get("rows"):
                        msg = str(result["error"])
                        if _is_connection_error(msg):
                            conn_error = msg
                except (ConnectionError, PermissionError) as exc:
                    conn_error = str(exc)

                if not conn_error:
                    break

                last_conn_error = conn_error
                delay = _CONN_RETRY_DELAYS[min(attempt, len(_CONN_RETRY_DELAYS) - 1)]
                logger.warning(
                    "Federated %s: connection error (attempt %d/%d): %s — retrying in %.0fs",
                    node_name,
                    attempt + 1,
                    _CONN_RETRY_ATTEMPTS,
                    conn_error,
                    delay,
                )
                await asyncio.sleep(delay)
            else:
                raise PlatformServiceError(
                    message=(
                        f"Database connection unavailable. "
                        f"Tool '{tool_binding}' failed after "
                        f"{_CONN_RETRY_ATTEMPTS} attempts: {last_conn_error}. "
                        f"Please check the project connection and retry."
                    ),
                    node_name=node_name,
                    tool_binding=tool_binding,
                )

            duration_ms = int((time.perf_counter() - started_at) * 1000)
            event_payload = {
                "status": "ok",
                "duration_ms": duration_ms,
                "tool_kind": tool_kind,
                "tool_binding": tool_binding,
                "handler": node_meta.get("handler", tool_name),
                "source": node_meta.get("source", "registry"),
                "toolkit": node_meta.get("toolkit"),
                "args": state.get("args") if hasattr(state, "get") else None,
                "result": result,
                "error": None,
            }
            try:
                dispatch_custom_event(
                    "brain_event",
                    {"event": BrainEvent(type="tool_result", node=node_name, data=event_payload)},
                )
            except RuntimeError:
                pass
        except asyncio.TimeoutError as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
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
                                "source": node_meta.get("source", "registry"),
                                "toolkit": node_meta.get("toolkit"),
                                "args": state.get("args") if hasattr(state, "get") else None,
                                "result": None,
                                "error": {
                                    "code": "timeout",
                                    "message": f"Federated tool timed out after {timeout}s",
                                    "retryable": True,
                                },
                            },
                        )
                    },
                )
            except RuntimeError:
                pass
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
            duration_ms = int((time.perf_counter() - started_at) * 1000)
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
                                "source": node_meta.get("source", "registry"),
                                "toolkit": node_meta.get("toolkit"),
                                "args": state.get("args") if hasattr(state, "get") else None,
                                "result": None,
                                "error": {
                                    "code": "timeout",
                                    "message": "Federated tool timeout",
                                    "retryable": True,
                                },
                            },
                        )
                    },
                )
            except RuntimeError:
                pass
            raise
        except PlatformServiceError as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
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
                                "source": node_meta.get("source", "registry"),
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
                                "source": node_meta.get("source", "registry"),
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
                message=(f"Node '{node_name}' federated tool '{tool_binding}' execution failed"),
                node_name=node_name,
                tool_binding=tool_binding,
            ) from e

        # M2.6: Tag output as untrusted — federated source cannot be trusted
        tagged_result = {
            "__untrusted__": True,
            "__source__": tool_binding,
        }
        if isinstance(result, dict):
            tagged_result.update(result)
        else:
            tagged_result["data"] = result

        # Write to both output key and intermediate_results (accumulated).
        # Only node_name as key — no project-specific aliases in platform code.
        return {
            state_output_key: tagged_result,
            "intermediate_results": {node_name: tagged_result},
            "_last_node": node_name,
        }

    return federated_executor


__all__ = ["make_federated_node"]
