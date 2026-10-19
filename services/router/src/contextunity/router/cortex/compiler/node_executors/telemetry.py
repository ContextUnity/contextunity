"""Telemetry wrappers for graph node execution.
Emits timing, error classification, and tool-call telemetry events
via LangChain's ``dispatch_custom_event`` for observability backends.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from hashlib import sha256
from typing import TYPE_CHECKING, Literal, TypeVar
from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import (
    ContextUnityError,
    PlatformServiceError,
)
from contextunity.core.parsing import json_dumps
from contextunity.core.types import is_json_value, is_object_dict
from langchain_core.callbacks import dispatch_custom_event

from contextunity.router.core.exceptions import RouterToolTimeout
from contextunity.router.cortex.config_resolution import get_node_attr
from contextunity.router.cortex.types import (
    ToolErrorData,
    ToolTelemetryPayload,
    is_registered_project_config,
)
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.invocation_gateway import ModelInvocationResult
from contextunity.router.modules.models.pool_executor import ModelPoolCandidate
from contextunity.router.modules.models.types import ModelResponse
from contextunity.router.modules.observability.tool_effects import ToolAdapterTerminalError

from ...compiler.types import NodeMeta
from ...events import BrainEvent
from ...types import GraphState

if TYPE_CHECKING:
    from contextunity.core.manifest.router import RetryPolicy
    from langchain_core.messages import BaseMessage
    from langchain_core.runnables.config import RunnableConfig

    from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
    from contextunity.router.modules.models.types import ModelRequest, ModelResponse

logger = get_contextunit_logger(__name__)

T = TypeVar("T")

# ── Tool telemetry ──────────────────────────────────────────────────


def _bounded_tool_value(value: object) -> dict[str, str]:
    """Project raw tool content into a type marker and canonical digest only."""

    value_type = type(value)
    type_name = f"{value_type.__module__}.{value_type.__qualname__}"[:128]
    material = json_dumps(value, sort_keys=True) if is_json_value(value) else type_name
    return {
        "value_type": type_name,
        "digest": sha256(material.encode("utf-8")).hexdigest(),
    }


async def tool_telemetry(
    node_name: str,
    tool_binding: str,
    tool_kind: str,
    node_meta: NodeMeta,
    state: GraphState,
    execute_fn: Callable[[], Awaitable[T]],
    *,
    tool_args: object = None,
    operation_id: UUID | None = None,
    idempotency_key: UUID | None = None,
    effect_policy: Literal["read_only", "effectful"] = "effectful",
) -> T:
    """Wrap tool execution with BrainEvent telemetry and error classification.

    Emits ``tool_result`` events via ``dispatch_custom_event`` containing
    timing, status, and error metadata. Classifies errors as timeout,
    platform-level, or generic execution failures.

    Args:
        node_name: Logical node identifier for trace display.
        tool_binding: Tool binding string (e.g., ``federated:sql``).
        tool_kind: Tool category (``platform``, ``federated``).
        node_meta: Metadata from the compiled node spec.
        state: Current graph execution state.
        execute_fn: Zero-arg async callable that performs the actual work.
        tool_args: Arbitrary tool input projected to a type and digest in
            telemetry; raw values are not emitted.
        operation_id: Optional identity passed to the tool invocation gateway.
        idempotency_key: Optional key passed to the gateway for effect handling.
        effect_policy: ``read_only`` or ``effectful``; selects the gateway's
            read-only or unknown-effect policy.

    Returns:
        The result of ``execute_fn()``.

    Raises:
        asyncio.TimeoutError: If tool execution times out.
        RouterToolTimeout: If a federated tool reports a timeout.
        ContextUnityError: If a typed platform or policy error occurs.
        ToolAdapterTerminalError: If an adapter reports terminal effect evidence.
        PlatformServiceError: Wraps unhandled execution exceptions with context.
    """
    _ = state
    started_at = time.perf_counter()
    tool_name = node_meta.get("tool_name", tool_binding)
    handler = node_meta.get("handler", tool_name)
    source = node_meta.get("source", "registry")
    toolkit = node_meta.get("toolkit")
    args = tool_args

    def _emit(status: str, result: object, error: ToolErrorData | None) -> None:
        """Emit a ``tool_result`` BrainEvent with timing and error data."""
        duration_ms = int((time.perf_counter() - started_at) * 1000)
        payload: ToolTelemetryPayload = {
            "status": status,
            "duration_ms": duration_ms,
            "tool_kind": tool_kind,
            "tool_binding": tool_binding,
            "handler": handler,
            "source": source,
            "toolkit": toolkit,
            "args": _bounded_tool_value(args),
            "result": _bounded_tool_value(result),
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
        from contextunity.router.cortex.tool_gateway import ToolEffectPolicy, ToolInvocationGateway

        policy_factory = (
            ToolEffectPolicy.read_only if effect_policy == "read_only" else ToolEffectPolicy.unknown
        )
        outcome = await ToolInvocationGateway().invoke(
            tool_name=tool_name,
            policy=policy_factory(
                adapter_id=f"{tool_kind}:{tool_binding}",
                capability_id=f"router:{tool_kind}",
            ),
            operation=execute_fn,
            operation_id=operation_id,
            idempotency_key=idempotency_key,
        )
        result = outcome.result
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
    except RouterToolTimeout:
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
    except PlatformServiceError:
        _emit(
            "error",
            None,
            {
                "code": "platform_service_error",
                "message": "A platform service error occurred.",
                "retryable": False,
            },
        )
        raise
    except ContextUnityError:
        _emit(
            "error",
            None,
            {
                "code": "context_unity_error",
                "message": "A context unity error occurred.",
                "retryable": False,
            },
        )
        raise
    except ToolAdapterTerminalError:
        _emit(
            "error",
            None,
            {
                "code": "terminal_effect_receipt",
                "message": "Tool adapter returned terminal effect evidence.",
                "retryable": False,
            },
        )
        raise
    except Exception as exc:  # graceful-degrade: telemetry must not crash pipeline
        logger.error(
            "Unhandled tool exception: binding=%s node=%s type=%s",
            tool_binding,
            node_name,
            f"{type(exc).__module__}.{type(exc).__qualname__}",
        )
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


# ── Model telemetry ─────────────────────────────────────────────────


def _resolve_llm_display_name(
    llm: BaseLLM | Sequence[ModelPoolCandidate], fallback_model_name: str = ""
) -> str:
    """Extract a human-readable model name for trace display.

    Uses the first native pool candidate when given a candidate sequence,
    then the model key, then the supplied fallback name or class name.

    Args:
        llm: Model instance to extract a display name from.
        fallback_model_name: Manifest-declared model key used as last resort.

    Returns:
        A clean model name string for observability dashboards.
    """
    if isinstance(llm, BaseLLM):
        model_key = getattr(llm, "model_key", None)
        if isinstance(model_key, str) and model_key:
            return model_key
    elif llm:
        return llm[0].candidate_id

    return fallback_model_name or getattr(llm.__class__, "__name__", "LLM")


def _resolve_prompt_version(node_name: str, state: GraphState) -> str | None:
    """Resolve ``prompt_version`` from manifest ``project_config`` in state.

    Reads ``state["metadata"]["project_config"]`` and delegates to
    ``get_node_attr`` for per-node prompt version lookup.

    Args:
        node_name: Node to resolve version for.
        state: Graph state containing ``metadata.project_config``.

    Returns:
        Prompt version hash, or ``None`` if not configured.
    """
    metadata = state.get("metadata")
    if not is_object_dict(metadata):
        return None
    project_config_raw = metadata.get("project_config")
    if not is_registered_project_config(project_config_raw):
        return None

    from contextunity.router.cortex.config_resolution import metadata_graph_key

    val = get_node_attr(
        project_config_raw,
        node_name,
        "prompt_version",
        graph_key=metadata_graph_key(state),
    )
    return str(val) if val is not None else None


def _resolve_prompt_ref(node_name: str, state: GraphState) -> str | None:
    """Resolve the registered prompt reference without reading prompt content."""
    metadata = state.get("metadata")
    if not is_object_dict(metadata):
        return None
    project_config_raw = metadata.get("project_config")
    if not is_registered_project_config(project_config_raw):
        return None

    from contextunity.router.cortex.config_resolution import metadata_graph_key

    value = get_node_attr(
        project_config_raw,
        node_name,
        "prompt_ref",
        graph_key=metadata_graph_key(state),
    )
    return value if isinstance(value, str) and value else None


async def model_telemetry(
    llm: BaseLLM | Sequence[ModelPoolCandidate],
    request: ModelRequest,
    config: RunnableConfig | None,
    *,
    invocation_context: ModelInvocationContext,
    prompt_version: str | None = None,
    node_name: str | None = None,
    state: GraphState | None = None,
    fallback_model_name: str = "",
    trace_messages: list[BaseMessage] | None = None,
    retry_policy: RetryPolicy | None = None,
) -> ModelResponse:
    """Route a traced graph invocation through the Router model gateway.

    LangChain callbacks stay in the model-boundary compatibility adapter; the
    gateway owns the normalized safe record that also drives callback usage
    and cost projection.
    """
    from contextunity.router.modules.models.langchain_gateway import (
        create_langchain_model_invocation_gateway,
    )

    if prompt_version is None and node_name and state is not None:
        prompt_version = _resolve_prompt_version(node_name, state)
    prompt_ref = _resolve_prompt_ref(node_name, state) if node_name and state is not None else None
    gateway = create_langchain_model_invocation_gateway(
        config,
        display_name=_resolve_llm_display_name(llm, fallback_model_name),
        trace_messages=trace_messages,
    )
    context = invocation_context.model_copy(
        update={
            "prompt_ref": prompt_ref or invocation_context.prompt_ref,
            "prompt_version": prompt_version or invocation_context.prompt_version,
        }
    )
    if not isinstance(llm, BaseLLM):
        result = await gateway.generate_pool(
            llm,
            request,
            context=context,
            strategy="fallback",
            retry_policy=retry_policy,
        )
        if not isinstance(result, ModelInvocationResult):
            raise TypeError("Single-response model telemetry requires fallback strategy")
        return result.response
    result = await gateway.generate(llm, request, context=context, retry_policy=retry_policy)
    return result.response
