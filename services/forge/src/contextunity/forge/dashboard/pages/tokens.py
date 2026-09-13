"""Resolve token counts from trace payloads (token_usage + metadata.steps)."""

from __future__ import annotations

from contextunity.core.narrowing import as_int, as_json_dict, as_json_dict_list, as_str
from contextunity.core.types import JsonDict

__all__ = [
    "resolve_trace_token_totals",
    "apply_resolved_tokens_to_trace",
    "format_tokens_display",
]


def _leaf_tokens(step: JsonDict) -> int:
    tin = as_int(step.get("tokens_in"))
    tout = as_int(step.get("tokens_out"))
    if tin or tout:
        return tin + tout
    tok = step.get("tokens")
    if isinstance(tok, (int, float)):
        return as_int(tok)
    if isinstance(tok, dict):
        td = as_json_dict(tok)
        return sum(as_int(v) for v in td.values())
    return 0


def _sum_steps_tokens(steps: list[JsonDict]) -> tuple[int, int, int]:
    """Aggregate (input, output, total) from nested execution steps."""
    total_in = 0
    total_out = 0
    group_total = 0

    def walk(step_list: list[JsonDict]) -> None:
        nonlocal total_in, total_out
        for step in step_list:
            tin = as_int(step.get("tokens_in"))
            tout = as_int(step.get("tokens_out"))
            if tin or tout:
                total_in += tin
                total_out += tout
            children = as_json_dict_list(step.get("children"))
            if children:
                walk(children)

    walk(steps)

    for step in steps:
        if step.get("is_group"):
            cum = as_int(step.get("cumulative_tokens"))
            if cum:
                group_total += cum
        else:
            group_total += _leaf_tokens(step)

    if total_in or total_out:
        return total_in, total_out, total_in + total_out
    if group_total:
        return 0, 0, group_total
    return 0, 0, 0


def resolve_trace_token_totals(trace: JsonDict) -> tuple[int, int, int]:
    """Return ``(input_tokens, output_tokens, total_tokens)`` for a trace row."""
    tu = as_json_dict(trace.get("token_usage"))
    inp = as_int(tu.get("input_tokens"))
    out = as_int(tu.get("output_tokens"))
    total = inp + out

    # Closed terminal Trace/v1 and v2 use root usage as Brain-authoritative
    # totals, including valid zero values. Forge must not reconstruct them from
    # display steps, which may have a different shape.
    if as_str(trace.get("trace_schema_version")) in {
        "contextunity.execution-trace/v1",
        "contextunity.execution-trace/v2",
        "contextunity.execution-trace/v3",
        "contextunity.execution-trace/v4",
        "contextunity.execution-trace/v5",
        "contextunity.execution-trace/v6",
        "contextunity.execution-trace/v7",
    }:
        return inp, out, total

    if total:
        return inp, out, total

    meta = as_json_dict(trace.get("metadata"))
    steps = as_json_dict_list(meta.get("steps"))
    if steps:
        return _sum_steps_tokens(steps)

    nested = as_json_dict_list(trace.get("nested_steps"))
    if nested:
        return _sum_steps_tokens(nested)

    return 0, 0, 0


def format_tokens_display(inp: int, out: int, total: int) -> tuple[str, str]:
    """Build list-cell display strings ``(primary, detail)``."""
    if total <= 0:
        return "", ""
    primary = f"{total:,}"
    if inp or out:
        detail = f"{inp:,} in / {out:,} out"
    else:
        detail = ""
    return primary, detail


def apply_resolved_tokens_to_trace(trace: JsonDict) -> tuple[int, int, int]:
    """Normalize ``token_usage`` + display fields on ``trace``; return token triple."""
    inp, out, total = resolve_trace_token_totals(trace)
    tu = as_json_dict(trace.get("token_usage"))
    if inp or out:
        tu["input_tokens"] = inp
        tu["output_tokens"] = out
    if total:
        tu["total_tokens"] = total
        trace["token_usage"] = tu
    primary, detail = format_tokens_display(inp, out, total)
    trace["tokens_display"] = primary
    trace["tokens_detail"] = detail
    trace["total_tokens"] = total
    return inp, out, total
