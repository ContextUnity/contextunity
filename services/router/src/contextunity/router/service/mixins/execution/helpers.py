"""Shared state preparation and response formatting for execution mixin handlers."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from langchain_core.callbacks.base import BaseCallbackHandler
    from langchain_core.runnables import RunnableConfig
    from langgraph.graph.state import CompiledStateGraph


from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.core.registry import graph_registry
from contextunity.router.modules.observability import LangfuseRequestCtx, get_langfuse_callbacks
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.tools.schemas import TotalTokenUsage
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.shield_check import ShieldCheckResult

from .types import (
    ExecutionContext,
    ExecutionMetadata,
    GraphInput,
    GraphResult,
    ProjectGraphMap,
    SecurityFlags,
    TenantConfigMap,
)

logger = get_contextunit_logger(__name__)


def _resolve_tenant_id(token: ContextToken | None) -> str:
    """Derive tenant_id from token. Token is the single point of truth."""
    if token and getattr(token, "allowed_tenants", ()):
        return token.allowed_tenants[0]
    return "default"


def build_execution_token(
    token: ContextToken,
    *,
    agent_id: str | None = None,
    platform: str | None = None,
) -> ContextToken:
    """Attenuate a project token for graph execution.

    Pure attenuation — NO permission augmentation.
    The root token (minted by SDK's `mint_client_token`) carries
    scopes needed by SecureNode/SecureTool (tool:*, shield:secrets:read,
    privacy:*, graph:*). This function only sets the agent_id for
    provenance tracking.
    """
    from contextunity.core.tokens import TokenBuilder

    # Determine the provenance identity for this execution entry
    effective_agent_id = f"agent:{agent_id}" if agent_id else None

    # If no identity to set, return token unchanged
    if not effective_agent_id and not platform:
        return token

    # For tokens without upstream provenance, inject platform origin
    # so the execution chain doesn't look orphaned.
    has_provenance = bool(getattr(token, "provenance", ()))

    if not has_provenance and platform:
        # Bootstrap provenance with platform origin, then attenuate with agent_id
        clean_platform = platform if not platform.startswith("agent:") else platform[6:]
        token = dataclasses.replace(token, provenance=(clean_platform,))

    # If the token lacks a user identity (e.g. Server-to-Server Project Key),
    # we enforce a sandboxed identity to prevent Prompt Injection IDOR.
    if getattr(token, "user_id", None) is None:
        namespace = getattr(token, "user_namespace", "")
        sandbox_id = "platform" if namespace == "system" else "anonym"
        token = dataclasses.replace(token, user_id=sandbox_id)

    if effective_agent_id:
        return TokenBuilder().attenuate(
            token,
            agent_id=effective_agent_id,
        )

    return token


def extract_last_user_msg(input_data: Mapping[str, object]) -> str:
    """Extract the last user message from execution input."""
    messages = input_data.get("messages")
    if isinstance(messages, list):
        for m in reversed(messages):
            role = None
            content = None
            if hasattr(m, "role"):
                role = getattr(m, "role")
                content = getattr(m, "content", None)
            elif isinstance(m, dict):
                role = next((v for k, v in m.items() if str(k) == "role"), None)
                content = next((v for k, v in m.items() if str(k) == "content"), None)
            if str(role) == "user" and content:
                return str(content)
    elif "input" in input_data and isinstance(input_data["input"], str):
        return input_data["input"]
    return ""


def resolve_graph(
    graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap
) -> tuple[str, CompiledStateGraph[Any]]:
    """Resolve graph name and build graph instance.

    Returns:
        (resolved_graph_name, compiled_graph)
    """
    logger.info(
        "resolve_graph: name=%s, tenant=%s, project_graphs keys=%s, registry=%s",
        graph_name,
        tenant_id,
        list(project_graphs.keys()),
        graph_registry.has(graph_name),
    )
    if not graph_registry.has(graph_name):
        # ── Phase 8 Multi-Graph resolution ──
        # If graph_name has logic (e.g. "{project_id}:{graph_name}")
        # We need to map the provided graph_name string to parts.
        parts = graph_name.split(":", 1) if graph_name else [graph_name]
        project_id = parts[0]

        graph_entry = project_graphs.get(project_id)
        if not graph_entry:
            raise ConfigurationError(
                message=f"No graph registered for agent '{graph_name}' (Tenant: {tenant_id})",
            )

        if len(parts) > 1:
            # Explicit sub-graph requested (e.g. "my_project:gardener")
            sub_graph = parts[1]
            resolved = graph_entry.get(sub_graph)
            if not resolved:
                raise ConfigurationError(
                    message=f"Graph '{sub_graph}' not registered in multi-graph map for '{project_id}'",
                )
            graph_name = resolved
        else:
            # Fallback to default
            resolved = graph_entry.get("default")
            if not resolved:
                raise ConfigurationError(
                    message=f"No default graph configured in multi-graph map for '{project_id}'",
                )
            graph_name = resolved

        if not graph_registry.has(graph_name):
            raise ConfigurationError(
                message=f"Graph '{graph_name}' resolved but not found in registry",
            )

    builder = graph_registry.get(graph_name)
    return graph_name, builder()


def _redact_sensitive_keys(data: object) -> object:
    """Recursively redact large or sensitive values for observability persistence.

    Domain considerations:
    - contextunity.brain (Storage/UI): Redact bulky texts (`_prompt`, `_prompts`, `schema_description`)
      to prevent DB bloat and ensure fast rendering in contextunity.view traces.
    - contextunity.shield (Security): Redact cryptographic artifacts (`_signature`) from
      telemetry to minimize exposure of verification hashes outside the execution boundary.
    """
    if isinstance(data, dict):
        return {
            k: "**REDACTED**"
            if isinstance(k, str)
            and (k.endswith(("_signature", "_prompt", "_prompts")) or k == "schema_description")
            else _redact_sensitive_keys(v)
            for k, v in data.items()
        }
    return [_redact_sensitive_keys(i) for i in data] if isinstance(data, list) else data


_LANGFUSE_KEYS = (
    "langfuse_project_id",
    "langfuse_public_key",
    "langfuse_secret_key",
    "langfuse_host",
    "langfuse_trace_id",
    "langfuse_trace_url",
)


def _clean_for_trace(metadata: dict[str, object]) -> dict[str, object]:
    """Prepare execution metadata for Brain trace persistence.

    Domain boundary: contextunity.router (Execution) -> contextunity.brain (Observability).
    The `project_config` contains heavy manifest definitions needed by contextunity.router
    at runtime (e.g., SecureNode verification, tool resolution).
    Before sending this payload over gRPC to Brain, we redact payload-heavy and
    security-sensitive properties, preserving only the structural telemetry data.
    """
    clean_meta = dict(metadata)
    config = clean_meta.get("project_config")

    if isinstance(config, dict):
        # Apply domain-appropriate redactions to the manifest configuration
        clean_meta["project_config"] = _redact_sensitive_keys(config)

    # 1. Target both the root metadata and the nested config for cleanup/sorting
    targets: list[dict[str, object]] = [clean_meta]
    nested_cfg = clean_meta.get("project_config")
    if isinstance(nested_cfg, dict):
        targets.append(nested_cfg)

    is_langfuse_enabled = clean_meta.get("langfuse_enabled", False)

    # Base UI keys: always show whether it's enabled or not
    ui_bottom_keys = ["langfuse_enabled"]

    if is_langfuse_enabled:
        # Include all actual Langfuse telemetry details
        ui_bottom_keys.extend(_LANGFUSE_KEYS)

    # Ensure provenance is strictly at the bottom
    ui_bottom_keys.append("_inner_provenance")

    for target in targets:
        if not is_langfuse_enabled:
            # Strip out all Langfuse details when perfectly disabled
            for k in _LANGFUSE_KEYS:
                target.pop(k, None)

        # 2. Swap keys to the end so they stack neatly in the contextunity.view UI
        for k in ui_bottom_keys:
            if k in target:
                target[k] = target.pop(k)

    return clean_meta


def prepare_execution(
    params: ExecuteAgentPayload,
    tenant_id: str,
    token: ContextToken,
    tenant_configs: TenantConfigMap,
) -> ExecutionContext:
    """Prepare execution input, metadata, and callbacks."""
    project_config = tenant_configs.get(tenant_id, {})
    execution_input = params.input.copy()
    metadata = execution_input.get("metadata", {})
    if not isinstance(metadata, dict):
        metadata = {}

    metadata["tenant_id"] = tenant_id
    metadata["agent_id"] = params.agent_id or ""
    metadata["platform"] = metadata.get("platform") or "grpc"

    # Fully intact config for the graph runtime
    metadata["project_config"] = project_config

    execution_input["metadata"] = metadata

    effective_user_id = getattr(token, "user_id", None) if token else None

    if effective_user_id:
        metadata["user_id"] = effective_user_id

    # Build per-request Langfuse context from project-supplied metadata
    langfuse_ctx = LangfuseRequestCtx.from_metadata(metadata)

    callbacks = get_langfuse_callbacks(
        session_id=metadata.get("session_id", ""),
        user_id=effective_user_id,
        platform=metadata.get("platform", ""),
        langfuse_ctx=langfuse_ctx,
    )

    # Ensure the actual enabled state is stored back in metadata
    # so contextunity.view can display the 'Langfuse (Disabled)' badge
    metadata["langfuse_enabled"] = langfuse_ctx.enabled

    auto_tracer = BrainAutoTracer()
    if hasattr(callbacks, "callbacks"):
        cb_list = getattr(callbacks, "callbacks")
        if isinstance(cb_list, list):
            cb_list.append(auto_tracer)
    elif isinstance(callbacks, list):
        callbacks.append(auto_tracer)

    return ExecutionContext(
        execution_input, metadata, effective_user_id, callbacks, auto_tracer, langfuse_ctx
    )


def merge_token_usage(auto_tracer: BrainAutoTracer, state: GraphResult) -> TotalTokenUsage:
    """Merge token usage from AutoTracer callbacks and graph state."""
    auto_tokens = auto_tracer.get_token_usage()
    raw = state.get("_token_usage", {}) if isinstance(state, dict) else {}
    state_tokens = raw if isinstance(raw, dict) else {}
    return {
        "input_tokens": int(
            max(auto_tokens.get("input_tokens", 0), state_tokens.get("input_tokens", 0))
        ),
        "output_tokens": int(
            max(auto_tokens.get("output_tokens", 0), state_tokens.get("output_tokens", 0))
        ),
        "total_cost": float(
            max(auto_tokens.get("total_cost", 0.0), state_tokens.get("total_cost", 0.0))
        ),
    }


def extract_answer(result: GraphResult) -> str:
    """Extract final answer content from graph result."""
    messages = result.get("messages")
    if not isinstance(messages, list) or not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    return str(content)[:5000] if content else ""


def serialize_messages(result: GraphResult) -> GraphResult:
    """Convert LangChain BaseMessage objects in ``result["messages"]`` to plain dicts.

    LangGraph returns BaseMessage instances that can't cross the gRPC protobuf
    boundary. This mutates the result in-place (and returns it for chaining).

    The type signature is ``GraphResult → GraphResult`` because both BaseMessage
    and dict are ``object`` — the transformation is invisible at the type level.
    """
    messages = result.get("messages")
    if not isinstance(messages, list):
        return result
    serialized = []
    for m in messages:
        dump = getattr(m, "model_dump", None)
        if callable(dump):
            serialized.append(dump())
        else:
            legacy = getattr(m, "dict", None)
            if callable(legacy):
                serialized.append(legacy())
            else:
                serialized.append(m)
    result["messages"] = serialized
    return result


def _build_security_flags(
    guard_result: ShieldCheckResult | None,
    provenance: list[str],
    error: str,
) -> SecurityFlags:
    """Build security context flags for trace persistence (contextunity.view badges)."""
    flags: SecurityFlags = {}

    if guard_result is not None:
        flags["shield_enabled"] = guard_result.mode == "shield"
        flags["shield_mode"] = guard_result.mode

    def _provenance_indicates_pii(s: str) -> bool:
        if not isinstance(s, str):
            return False
        if s.startswith("pii:"):
            return True
        # secure_node records router privacy scope as privacy:pii_applied
        return s == "privacy:pii_applied" or s.startswith("privacy:pii")

    flags["pii_masking_enabled"] = any(_provenance_indicates_pii(s) for s in provenance)

    try:
        from contextunity.core.config import get_core_config as _get_shared_cfg
        from contextunity.core.discovery.crypto import _should_encrypt

        cfg = _get_shared_cfg()
        redis_url = cfg.redis.url or ""
        flags["redis_enabled"] = bool(cfg.redis.enabled and redis_url)
        flags["redis_tls"] = redis_url.startswith("rediss://")
        flags["redis_encrypted"] = _should_encrypt()
    except Exception:  # graceful-degrade: trace error must not crash execution
        pass  # Redis flags simply absent — view dashboard handles missing keys

    if error:
        flags["error"] = error

    return flags


async def log_execution_trace(
    *,
    auto_tracer: BrainAutoTracer,
    result: GraphResult,
    token: ContextToken | None,
    tenant_id: str,
    params: ExecuteAgentPayload,
    metadata: ExecutionMetadata,
    effective_user_id: str | None,
    graph_name: str,
    wall_ms: int,
    last_user_msg: str,
    guard_result: ShieldCheckResult | None,
    execution_input: GraphInput,
    stream: bool = False,
    error: str = "",
) -> None:
    """Log execution trace to Brain via brain_trace_tools.

    Calls the underlying async function directly (not via LangChain ainvoke)
    because this is an infrastructure call — LangChain schema validation on
    TypedDict annotations (ToolCallSummary, TotalTokenUsage) causes
    ``'dict' object is not callable`` errors.
    """
    try:
        from contextunity.router.modules.tools.brain_trace_tools import (
            log_execution_trace as _trace_fn,
        )

        token_usage = merge_token_usage(auto_tracer, result)
        answer_content = extract_answer(result)

        base_prov: list[str] = (
            list(token.provenance) if token and hasattr(token, "provenance") else []
        )
        raw_prov = metadata.get("_inner_provenance", [])
        inner_prov: list[str] = (
            [s for s in raw_prov if isinstance(s, str)] if isinstance(raw_prov, list) else []
        )

        provenance_flat = base_prov + inner_prov

        steps_list = auto_tracer.get_nested_steps()
        if error:
            metadata["graph_error"] = error
            from contextunity.router.modules.tools.schemas import TraceStep

            steps_list.append(
                TraceStep(
                    step=len(steps_list),
                    iteration=0,
                    type="tool_result",
                    tool="graph_failure",
                    status="error",
                    result=error,
                )
            )

        sec_flags = _build_security_flags(guard_result, inner_prov, error)

        trace_user_id = effective_user_id or "platform"
        trace_metadata = _clean_for_trace(metadata)
        trace_metadata["user_id"] = trace_user_id

        messages = execution_input.get("messages")
        msg_count = len(messages) if isinstance(messages, list) else 0

        # _trace_fn is a LangChain @tool (StructuredTool). We call the raw
        # coroutine directly to skip schema validation that chokes on TypedDict.
        _coro = getattr(_trace_fn, "coroutine")
        await _coro(
            tenant_id=tenant_id,
            agent_id=params.agent_id or "",
            session_id=str(metadata.get("session_id", "")),
            user_id=trace_user_id,
            graph_name=graph_name,
            tool_calls=auto_tracer.get_tool_calls_summary(),
            token_usage=token_usage,
            timing_ms=wall_ms,
            steps=steps_list,
            platform=str(metadata.get("platform", "")),
            model_key=str(metadata.get("model_key", "")),
            iterations=1,
            message_count=msg_count,
            user_query=last_user_msg,
            final_answer=answer_content,
            metadata=trace_metadata,
            provenance=provenance_flat,
            security_flags=sec_flags,
        )
    except Exception as tr_err:  # graceful-degrade: trace error must not crash execution
        logger.warning("Trace logging failed: %s", tr_err, exc_info=True)


def build_run_config(
    user_config: Mapping[str, object] | None,
    callbacks: list[BaseCallbackHandler],
) -> RunnableConfig:
    """Build a ``RunnableConfig`` from raw payload dict and callbacks.

    Copies only keys defined by ``RunnableConfig`` (TypedDict) from *base*,
    then injects *callbacks*.
    """
    from langchain_core.runnables import RunnableConfig

    valid_keys = frozenset(RunnableConfig.__annotations__)
    filtered: dict[str, Any] = (
        {k: user_config[k] for k in valid_keys if k in user_config and k != "callbacks"}
        if user_config
        else {}
    )
    filtered["callbacks"] = callbacks
    return RunnableConfig(**filtered)
