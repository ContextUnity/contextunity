"""Private execution-trace projection helpers for the Forge trace detail page."""

from __future__ import annotations

import ast
import json

from contextunity.core.narrowing import (
    as_float,
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_str,
    json_dict_list_as_json,
)
from contextunity.core.sdk.types import BrainReadEvidenceWire
from contextunity.core.types import JsonDict
from pydantic import ValidationError

from .cost import estimate_trace_cost

_EXECUTION_TRACE_SCHEMA_VERSIONS = frozenset(
    {
        "contextunity.execution-trace/v1",
        "contextunity.execution-trace/v2",
        "contextunity.execution-trace/v3",
        "contextunity.execution-trace/v4",
        "contextunity.execution-trace/v5",
        "contextunity.execution-trace/v6",
        "contextunity.execution-trace/v7",
    }
)


def is_execution_trace_schema(schema_version: str) -> bool:
    """Identify the closed family whose root usage is authoritative."""
    return schema_version in _EXECUTION_TRACE_SCHEMA_VERSIONS


def project_v7_graph_first_reads(trace: JsonDict) -> None:
    """Expose only Core-validated, content-free v7 graph-first evidence."""
    control_evidence = as_json_dict(trace.get("control_evidence"))
    brain_reads = json_dict_list_as_json(_project_graph_first_brain_reads(control_evidence))
    trace["brain_reads"] = brain_reads
    trace["control_evidence"] = {"brain_reads": brain_reads}


def _project_graph_first_brain_reads(control_evidence: JsonDict) -> list[JsonDict]:
    """Reject malformed or expanded graph-first evidence before template projection."""
    projected: list[JsonDict] = []
    for raw_read in as_json_dict_list(control_evidence.get("brain_reads")):
        try:
            read = BrainReadEvidenceWire.model_validate(raw_read)
        except ValidationError:
            continue
        explanation = read.retrieval_explanation
        if read.query_kind != "graph_first" or explanation is None:
            continue
        projected.append(
            {
                "query_kind": read.query_kind,
                "requested_depth": read.requested_depth,
                "effective_depth": read.effective_depth,
                "outcome": read.outcome,
                "degraded": read.degraded,
                "queue_wait_ms": read.queue_wait_ms,
                "duration_ms": read.duration_ms,
                "retryable": read.retryable,
                "fault_ref": None,
                "retrieval_explanation": {
                    "outcome": explanation.outcome,
                    "source": explanation.source,
                    "fallback": explanation.fallback,
                    "matched_ref_count": explanation.matched_ref_count,
                },
            }
        )
    return projected


def format_step_json_fields(step: JsonDict) -> None:
    """Pretty print retained legacy step JSON without accepting arbitrary objects."""
    for key in ("args_json", "result_json"):
        value = as_str(step.get(key))
        if not value:
            continue
        try:
            step[key] = json.dumps(json.loads(value), indent=2, ensure_ascii=False)
        except Exception:
            try:
                step[key] = json.dumps(ast.literal_eval(value), indent=2, ensure_ascii=False)
            except Exception:
                pass


def step_token_total(step: JsonDict) -> int:
    """Read one legacy step's bounded token total."""
    input_tokens = as_int(step.get("tokens_in"))
    output_tokens = as_int(step.get("tokens_out"))
    raw_tokens = step.get("tokens")
    if input_tokens or output_tokens:
        return input_tokens + output_tokens
    if isinstance(raw_tokens, dict):
        return sum(as_int(value) for value in as_json_dict(raw_tokens).values())
    return as_int(raw_tokens)


def enrich_steps(
    steps: list[JsonDict],
    trace: JsonDict,
    prompt_versions: dict[str, list[str]],
    *,
    estimate_missing_cost: bool = True,
) -> tuple[int, int, float]:
    """Calculate journey presentation fields without changing trace root totals."""
    total_steps = 0
    aggregate_tokens = 0
    aggregate_usd = 0.0
    model_key = as_str(trace.get("model_key"))
    for step in steps:
        step.setdefault("tool", as_str(step.get("node")) or as_str(step.get("name")))
        step["display_name"] = (
            as_str(step.get("tool"))
            or as_str(step.get("node"))
            or as_str(step.get("name"))
            or as_str(step.get("type"))
            or "Unknown"
        )
        if as_str(step.get("type")) == "assistant":
            step_tool = as_str(step.get("tool"))
            tool_versions = prompt_versions.get(step_tool)
            if step_tool and tool_versions:
                step["prompt_version"] = tool_versions.pop(0)
        format_step_json_fields(step)
        token_total = step_token_total(step)
        step["tokens"] = token_total
        step_usd = as_float(step.get("cost_usd"))
        if (
            estimate_missing_cost
            and step_usd == 0.0
            and token_total > 0
            and not step.get("is_group")
        ):
            step_usd = estimate_trace_cost(
                {
                    "token_usage": {
                        "input_tokens": as_int(step.get("tokens_in")),
                        "output_tokens": as_int(step.get("tokens_out")),
                    },
                    "metadata": {"model_key": as_str(step.get("tool")) or model_key},
                }
            )
            step["cost_usd"] = step_usd
        step_aggregate_tokens = token_total
        step_aggregate_usd = step_usd
        step_count = 0 if step.get("ignore") else 1
        preset_cumulative = as_int(step.get("cumulative_tokens")) if step.get("is_group") else 0
        children = as_json_dict_list(step.get("children"))
        if children:
            child_count, child_tokens, child_usd = enrich_steps(
                children,
                trace,
                prompt_versions,
                estimate_missing_cost=estimate_missing_cost,
            )
            step_count += child_count - 1 if step.get("is_group") else child_count
            step_aggregate_tokens = max(step_aggregate_tokens, child_tokens, preset_cumulative)
            step_aggregate_usd = max(step_aggregate_usd, child_usd)
        elif preset_cumulative:
            step_aggregate_tokens = max(step_aggregate_tokens, preset_cumulative)
        if step.get("is_group"):
            step["cumulative_tokens"] = max(step_aggregate_tokens, preset_cumulative)
            step["cumulative_usd"] = max(as_float(step.get("cumulative_usd")), step_aggregate_usd)
        total_steps += step_count
        aggregate_tokens += step_aggregate_tokens
        aggregate_usd += step_aggregate_usd
    return total_steps, aggregate_tokens, aggregate_usd


def walk_flow(steps: list[JsonDict], messages_flow: list[JsonDict]) -> None:
    """Rebuild the legacy visible message flow from normalized journey steps."""
    for step in steps:
        if step.get("is_group"):
            children = as_json_dict_list(step.get("children"))
            if children:
                walk_flow(children, messages_flow)
            continue
        step_type = as_str(step.get("type"))
        if step_type == "system":
            messages_flow.append(
                {
                    "role": "system",
                    "label": "System Context",
                    "content": as_str(step.get("args_json")),
                    "icon": "🔧",
                }
            )
        elif step_type == "user":
            messages_flow.append(
                {
                    "role": "user",
                    "label": "User msg / Task",
                    "content": as_str(step.get("args_json")),
                }
            )
        elif step_type == "tool_call":
            tool_name = as_str(step.get("tool"), default="tool")
            messages_flow.append(
                {
                    "role": "assistant",
                    "label": f"Tool Call: {tool_name}",
                    "content": as_str(step.get("args_json")),
                }
            )
            if step.get("has_result"):
                result = as_str(step.get("result_json"))
                messages_flow.append(
                    {
                        "label": f"Tool Result: {tool_name}",
                        "content": result if len(result) < 10000 else result[:10000] + "...",
                    }
                )
        elif step_type == "assistant":
            messages_flow.append(
                {
                    "role": "assistant",
                    "label": "Assistant Response",
                    "content": as_str(step.get("args_json")),
                }
            )


def graph_flow_for_steps(steps: list[JsonDict]) -> list[str]:
    """Collect the ordered distinct tool journey for dashboard graph metadata."""
    graph_flow: list[str] = []
    seen_tools: set[str] = set()

    def collect(current_steps: list[JsonDict]) -> None:
        for step in current_steps:
            tool = as_str(step.get("tool"))
            step_type = as_str(step.get("type"))
            if tool and step_type in ("tool", "tool_call", "assistant") and tool not in seen_tools:
                seen_tools.add(tool)
                graph_flow.append(tool)
            children = as_json_dict_list(step.get("children"))
            if children:
                collect(children)

    collect(steps)
    return graph_flow


def provenance_has_pii(provenance_entry: str) -> bool:
    """Recognize only the existing closed provenance markers for PII masking."""
    return (
        provenance_entry.startswith("pii:")
        or provenance_entry == "privacy:pii_applied"
        or provenance_entry.startswith("privacy:pii")
    )
