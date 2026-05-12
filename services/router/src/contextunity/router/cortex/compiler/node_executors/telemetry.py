import asyncio
import time
from typing import Awaitable, Callable, TypeVar

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import (
    ContextUnityError,
    FederatedToolTimeout,
    PlatformServiceError,
)
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.cortex.types import ToolErrorData, ToolTelemetryPayload

from ...compiler.types import NodeMeta
from ...events import BrainEvent
from ...types import GraphState

logger = get_contextunit_logger(__name__)

T = TypeVar("T")


async def with_tool_telemetry(
    node_name: str,
    tool_binding: str,
    tool_kind: str,
    node_meta: NodeMeta,
    state: GraphState,
    execute_fn: Callable[[], Awaitable[T]],
    *,
    tool_args: object = None,
) -> T:
    """Wrap tool execution with BrainEvent telemetry and standardized error handling."""
    started_at = time.perf_counter()
    tool_name = node_meta.get("tool_name", tool_binding)
    handler = node_meta.get("handler", tool_name)
    source = node_meta.get("source", "registry")
    toolkit = node_meta.get("toolkit")
    args = tool_args

    def _emit(status: str, result: object, error: ToolErrorData | None) -> None:
        duration_ms = int((time.perf_counter() - started_at) * 1000)
        payload: ToolTelemetryPayload = {
            "status": status,
            "duration_ms": duration_ms,
            "tool_kind": tool_kind,
            "tool_binding": tool_binding,
            "handler": handler,
            "source": source,
            "toolkit": toolkit,
            "args": args,
            "result": result,
            "error": error,
        }
        try:
            dispatch_custom_event(
                "brain_event",
                {"event": BrainEvent(type="tool_result", node=node_name, data=payload)},
            )
        except RuntimeError:
            pass

    try:
        result = await execute_fn()
        _emit("ok", result, None)
        return result
    except asyncio.TimeoutError:
        _emit(
            "error",
            None,
            {
                "code": "timeout",
                "message": "Tool execution timed out",
                "retryable": True,
            },
        )
        raise
    except FederatedToolTimeout:
        _emit(
            "error",
            None,
            {
                "code": "timeout",
                "message": "Federated tool timeout",
                "retryable": True,
            },
        )
        raise
    except PlatformServiceError as e:
        _emit(
            "error",
            None,
            {
                "code": "platform_service_error",
                "message": getattr(e, "message", "A platform service error occurred."),
                "retryable": False,
            },
        )
        raise
    except ContextUnityError as e:
        _emit(
            "error",
            None,
            {
                "code": getattr(e, "code", "context_unity_error"),
                "message": getattr(e, "message", "A context unity error occurred."),
                "retryable": False,
            },
        )
        raise
    except Exception as exc:
        logger.exception("Unhandled exception in tool %s on node %s", tool_binding, node_name)
        _emit(
            "error",
            None,
            {
                "code": "execution_error",
                "message": "An internal execution error occurred.",
                "retryable": False,
            },
        )
        raise PlatformServiceError(
            message=f"Node '{node_name}' tool '{tool_binding}' execution failed",
            node_name=node_name,
            tool_binding=tool_binding,
        ) from exc
