"""Legacy execution trace projection and redaction helpers."""

from __future__ import annotations

from contextunity.core.types import JsonDict, JsonValue, is_json_dict, is_object_list

from contextunity.router.cortex.types import (
    RegisteredGraphMap,
    RegisteredProjectConfig,
    RegisteredToolEntry,
    extract_message_content,
    serialize_message_object,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.tools.schemas import TotalTokenUsage
from contextunity.router.service.mixins.execution.metadata_helpers import (
    copy_execution_metadata,
)
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    GraphResult,
    SecurityFlags,
)
from contextunity.router.service.shield_check import ShieldCheckResult


def _redact_sensitive_keys(data: JsonValue) -> JsonValue:
    """Recursively redact large or sensitive values for observability persistence.

    Domain considerations:
    - contextunity.brain (Storage/UI): Redact bulky texts (`_prompt`, `_prompts`, `schema_description`)
      to prevent DB bloat and ensure fast rendering in ContextForge traces.
    - contextunity.shield (Security): Redact cryptographic artifacts (`_signature`) from
      telemetry to minimize exposure of verification hashes outside the execution boundary.
    """
    if is_json_dict(data):
        redacted: JsonDict = {}
        for key, value in data.items():
            if key.endswith(("_signature", "_prompt", "_prompts")) or key in (
                "schema_description",
                "model_secret_ref",
                "prompt_signature",
                "prompt_variants_ref",
            ):
                redacted[key] = "**REDACTED**"
            else:
                redacted[key] = _redact_sensitive_keys(value)
        return redacted
    if isinstance(data, list):
        return [_redact_sensitive_keys(item) for item in data]
    return data


def _redact_project_config(config: RegisteredProjectConfig) -> RegisteredProjectConfig:
    """Redact sensitive manifest fields while preserving registration shape."""
    result: RegisteredProjectConfig = {}
    policy = config.get("policy")
    if is_json_dict(policy):
        cleaned = _redact_sensitive_keys(policy)
        if is_json_dict(cleaned):
            result["policy"] = cleaned
    services = config.get("services")
    if is_json_dict(services):
        cleaned = _redact_sensitive_keys(services)
        if is_json_dict(cleaned):
            result["services"] = cleaned
    graph = config.get("graph")
    if is_json_dict(graph):
        redacted_graph: RegisteredGraphMap = {}
        for graph_key, graph_entry in graph.items():
            if not is_json_dict(graph_entry):
                continue
            cleaned_entry = _redact_sensitive_keys(graph_entry)
            if is_json_dict(cleaned_entry):
                redacted_graph[graph_key] = cleaned_entry
        if redacted_graph:
            result["graph"] = redacted_graph
    tools = config.get("tools")
    if isinstance(tools, list):
        redacted_tools: list[RegisteredToolEntry] = []
        for entry in tools:
            if not is_json_dict(entry):
                continue
            tool_entry: RegisteredToolEntry = {}
            name = entry.get("name")
            if isinstance(name, str):
                tool_entry["name"] = name
            tool_type = entry.get("type")
            if isinstance(tool_type, str):
                tool_entry["type"] = tool_type
            description = entry.get("description")
            if isinstance(description, str):
                tool_entry["description"] = description
            tool_config = entry.get("config")
            if is_json_dict(tool_config):
                cleaned_config = _redact_sensitive_keys(tool_config)
                if is_json_dict(cleaned_config):
                    tool_entry["config"] = cleaned_config
            if tool_entry:
                redacted_tools.append(tool_entry)
        if redacted_tools:
            result["tools"] = redacted_tools
    nodes = config.get("nodes")
    if isinstance(nodes, list):
        result["nodes"] = nodes
    return result


def _clean_for_trace(metadata: ExecutionMetadata) -> ExecutionMetadata:
    """Prepare execution metadata for Brain trace persistence.

    Domain boundary: contextunity.router (Execution) -> contextunity.brain (Observability).
    The `project_config` contains heavy manifest definitions needed by contextunity.router
    at runtime (e.g., SecureNode verification, tool resolution).
    Before sending this payload over gRPC to Brain, we redact payload-heavy and
    security-sensitive properties, preserving only the structural telemetry data.
    """
    clean_meta = copy_execution_metadata(metadata)
    config = clean_meta.get("project_config")

    if config is not None:
        clean_meta["project_config"] = _redact_project_config(config)

    # 1. Target both the root metadata and the nested config for cleanup/sorting
    nested_cfg = clean_meta.get("project_config")

    ui_bottom_keys = ["_inner_provenance"]
    for key in ui_bottom_keys:
        if key in clean_meta:
            clean_meta[key] = clean_meta.pop(key)
    if is_json_dict(nested_cfg):
        for key in ui_bottom_keys:
            if key in nested_cfg:
                nested_cfg[key] = nested_cfg.pop(key)

    return clean_meta


def _token_usage_floats(raw: object) -> dict[str, float]:
    """Extract numeric token usage fields from graph state."""
    if not is_json_dict(raw):
        return {}
    usage: dict[str, float] = {}
    for key in ("input_tokens", "output_tokens", "total_cost"):
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            usage[key] = float(value)
    return usage


def merge_token_usage(auto_tracer: BrainAutoTracer, state: GraphResult) -> TotalTokenUsage:
    """Merge token usage from AutoTracer callbacks and graph state."""
    auto_tokens = auto_tracer.get_token_usage()
    state_tokens = _token_usage_floats(state.get("_token_usage"))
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
    messages_raw = result.get("messages")
    if not is_object_list(messages_raw) or not messages_raw:
        return ""
    last_message = messages_raw[-1]
    content = extract_message_content(last_message)
    return content[:5000] if content else ""


def serialize_messages(result: GraphResult) -> GraphResult:
    """Convert LangChain BaseMessage objects in ``result["messages"]`` to plain dicts.

    LangGraph returns BaseMessage instances that can't cross the gRPC protobuf
    boundary. This mutates the result in-place (and returns it for chaining).

    The type signature is ``GraphResult → GraphResult`` because both BaseMessage
    and dict are ``object`` — the transformation is invisible at the type level.
    """
    messages_raw = result.get("messages")
    if not is_object_list(messages_raw):
        return result
    serialized: list[object] = []
    for message in messages_raw:
        serialized.append(serialize_message_object(message))
    result["messages"] = serialized
    return result


def _build_security_flags(
    guard_result: ShieldCheckResult | None,
    provenance: list[str],
    error: str,
) -> SecurityFlags:
    """Build security context flags for trace persistence (ContextForge badges)."""
    flags: SecurityFlags = {}

    if guard_result is not None:
        flags["shield_enabled"] = guard_result.mode == "shield"
        flags["shield_mode"] = guard_result.mode

    def _provenance_indicates_pii(s: str) -> bool:
        if s.startswith("pii:"):
            return True
        # secure_node records router privacy scope as privacy:pii_applied
        return s == "privacy:pii_applied" or s.startswith("privacy:pii")

    flags["pii_masking_enabled"] = any(_provenance_indicates_pii(s) for s in provenance)

    try:
        from contextunity.core.config import get_core_config as _get_shared_cfg

        cfg = _get_shared_cfg()
        redis_url = cfg.redis.url or ""
        flags["redis_enabled"] = bool(cfg.redis.enabled and redis_url)
        flags["redis_tls"] = redis_url.startswith("rediss://")
    except Exception:  # graceful-degrade: trace error must not crash execution
        pass  # Redis flags simply absent — view dashboard handles missing keys

    if error:
        flags["error"] = error

    return flags


__all__ = [
    "_build_security_flags",
    "_clean_for_trace",
    "_redact_project_config",
    "_redact_sensitive_keys",
    "extract_answer",
    "merge_token_usage",
    "serialize_messages",
]
